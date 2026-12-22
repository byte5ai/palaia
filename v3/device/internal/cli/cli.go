// Package cli is the `palaia` command line on a device.
package cli

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/agents"
	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/hub"
	"github.com/byte5ai/palaia/v3/device/internal/keystore"
	"github.com/byte5ai/palaia/v3/device/internal/run"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// Version is set at build time (-ldflags "-X …/cli.Version=3.1.0").
var Version = "dev"

// HubEnv lets the install script or a person name the hub without --hub.
const HubEnv = "PALAIA_HUB"

// NoBrowserEnv set to 1 keeps signin from opening a browser.
const NoBrowserEnv = "PALAIA_NO_BROWSER"

const usage = `palaia — use the credentials kept in your palaia hub from this device

Usage:
  palaia signin [--hub URL]    sign this device in to your palaia hub
  palaia signout [--local]     sign this device out and remove its key
                               (--local: forget it here only, after you
                               removed the device in your dashboard)
  palaia status                show the hub, this device and its credentials
  palaia run -- COMMAND [ARG…] run a command that can use your credentials
  palaia agents …              keep your AI apps' rules, instruction files
                               and hooks in sync (palaia agents help)
  palaia version               show the version

Programs started with "palaia run" see only placeholders (for example
HF_KEY=palaia-higgsfield-api:palaia). Your hub puts the real value into each
request on its way to the service; it never comes to this device.
`

// Main runs the command line and returns the exit code.
func Main(args []string, stdout, stderr io.Writer) int {
	if len(args) == 0 {
		fmt.Fprint(stderr, usage)
		return 2
	}
	ctx := context.Background()
	switch args[0] {
	case "signin":
		return report(stderr, signin(ctx, args[1:], stdout, stderr))
	case "signout":
		return report(stderr, signout(ctx, args[1:], stdout))
	case "status":
		return report(stderr, status(ctx, args[1:], stdout))
	case "run":
		return runCmd(ctx, args[1:], stderr)
	case "agents":
		return agents.Main(ctx, args[1:], agentsEnv(stdout, stderr))
	case "version", "--version", "-v":
		fmt.Fprintf(stdout, "palaia %s (%s-%s)\n", Version, runtime.GOOS, runtime.GOARCH)
		return 0
	case "help", "--help", "-h":
		fmt.Fprint(stdout, usage)
		return 0
	default:
		fmt.Fprintf(stderr, "palaia: unknown command %q\n\n%s", args[0], usage)
		return 2
	}
}

func report(stderr io.Writer, err error) int {
	if err == nil {
		return 0
	}
	fmt.Fprintf(stderr, "palaia: %v\n", err)
	return 1
}

// The keystore as signout uses it; variables so tests can make a keychain
// that cannot be read or written now (issue #934).
var (
	loadKey   = keystore.Load
	deleteKey = keystore.DeleteFrom
)

// Platform is how the hub lists this device, e.g. linux-amd64.
func Platform() string { return runtime.GOOS + "-" + runtime.GOARCH }

func deviceName() string {
	name, err := os.Hostname()
	if err != nil || name == "" {
		return "device"
	}
	return strings.TrimSuffix(name, ".local")
}

// signedIn returns the recorded sign-in and a hub client with its key.
// errNotSignedIn is what signedIn returns without a sign-in.
var errNotSignedIn = errors.New("this device is not signed in yet; run `palaia signin --hub https://your-palaia-address`")

func signedIn() (*state.Device, *hub.Client, error) {
	dev, err := state.Load()
	if err != nil {
		if errors.Is(err, state.ErrNotSignedIn) {
			return nil, nil, errNotSignedIn
		}
		return nil, nil, err
	}
	key, err := keystore.Load(dev.Hub, dev.KeyStore)
	if err != nil {
		if errors.Is(err, keystore.ErrNotFound) {
			return nil, nil, errors.New("this device's key is missing; run `palaia signout`, then `palaia signin` again")
		}
		return nil, nil, err
	}
	c, err := hub.New(dev.Hub, key)
	if err != nil {
		return nil, nil, err
	}
	return dev, c, nil
}

func signin(ctx context.Context, args []string, stdout, stderr io.Writer) error {
	fs := flag.NewFlagSet("signin", flag.ContinueOnError)
	fs.SetOutput(stderr)
	hubURL := fs.String("hub", os.Getenv(HubEnv), "your palaia hub's address")
	name := fs.String("name", deviceName(), "how this device is listed in your dashboard")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if fs.NArg() > 0 {
		return fmt.Errorf("unexpected argument %q", fs.Arg(0))
	}
	if dev, c, err := signedIn(); err == nil {
		want, nerr := hub.NormalizeURL(orDefault(*hubURL, dev.Hub))
		if nerr != nil {
			return nerr
		}
		if want != dev.Hub {
			return fmt.Errorf("this device is signed in to %s; run `palaia signout` first to sign in to %s", dev.Hub, want)
		}
		if _, err := c.Config(ctx); err == nil {
			fmt.Fprintf(stdout, "This device is already signed in to %s as %q.\n", dev.Hub, dev.Name)
			return nil
		} else if apiErr := (*hub.APIError)(nil); !errors.As(err, &apiErr) || apiErr.Status != 401 {
			return err
		}
		// The hub no longer knows the key (revoked): sign in afresh.
		_ = keystore.Delete(dev.Hub)
		_ = state.Clear()
	}
	if *hubURL == "" {
		return errors.New("no hub address given; use --hub https://your-palaia-address (the dashboard shows the full line under Devices)")
	}
	c, err := hub.New(*hubURL, "")
	if err != nil {
		return err
	}
	auth, err := c.Authorize(ctx, *name, Platform())
	if err != nil {
		return err
	}
	link := orDefault(auth.VerificationURIComplete, auth.VerificationURI)
	if link == "" {
		// The hub knows no address of its dashboard it can trust (it never
		// takes one from this request): confirm the code there by hand.
		msg := orDefault(auth.Message, "Open your palaia dashboard, go to Settings › Devices and confirm the code "+auth.UserCode+".")
		fmt.Fprintf(stdout, "To sign in this device as %q: %s\n", *name, msg)
		fmt.Fprintf(stdout, "The code works once and expires in %d minutes.\n\n", max(auth.ExpiresIn/60, 1))
	} else {
		fmt.Fprintf(stdout, "To sign in this device, open this page and approve %q:\n\n  %s\n\n", *name, link)
		fmt.Fprintf(stdout, "Or open %s and enter the code %s\n", auth.VerificationURI, auth.UserCode)
		fmt.Fprintf(stdout, "The code works once and expires in %d minutes.\n\n", max(auth.ExpiresIn/60, 1))
		if openBrowser(link) {
			fmt.Fprintln(stdout, "Your browser should now show the page.")
		}
	}
	fmt.Fprintln(stdout, "Waiting for your approval …")
	tok, err := poll(ctx, c, auth)
	if err != nil {
		return err
	}
	where, err := keystore.Store(c.Base, tok.DeviceKey)
	if err != nil {
		return err
	}
	dev := &state.Device{Hub: c.Base, ID: tok.Device.ID, Name: orDefault(tok.Device.Name, *name),
		Platform: orDefault(tok.Device.Platform, Platform()), KeyStore: where}
	if err := state.Save(dev); err != nil {
		_ = keystore.Delete(c.Base)
		return err
	}
	fmt.Fprintf(stdout, "\nThis device is signed in to %s as %q.\n", dev.Hub, dev.Name)
	fmt.Fprintf(stdout, "Its key is kept in %s.\n", keystore.Describe(where))
	fmt.Fprintln(stdout, "Next: give this device a credential in the dashboard, then start a program with `palaia run -- <command>`.")
	return nil
}

// sleep is replaced in tests.
var sleep = func(ctx context.Context, d time.Duration) error {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

func poll(ctx context.Context, c *hub.Client, auth *hub.Authorization) (*hub.Token, error) {
	interval := time.Duration(max(auth.Interval, 1)) * time.Second
	expires := time.Duration(max(auth.ExpiresIn, 1)) * time.Second
	ctx, cancel := context.WithTimeout(ctx, expires+interval)
	defer cancel()
	for {
		if err := sleep(ctx, interval); err != nil {
			return nil, errors.New("the code expired before it was approved; run `palaia signin` again")
		}
		tok, err := c.PollToken(ctx, auth.DeviceCode)
		if err == nil {
			return tok, nil
		}
		var apiErr *hub.APIError
		if !errors.As(err, &apiErr) {
			// A network hiccup: keep waiting until the code expires.
			continue
		}
		switch apiErr.Code {
		case "authorization_pending":
		case "slow_down":
			interval += 5 * time.Second
		case "expired_token":
			return nil, errors.New("the code expired before it was approved; run `palaia signin` again")
		case "access_denied":
			return nil, errors.New("the sign-in was denied in the dashboard")
		default:
			return nil, err
		}
	}
}

func openBrowser(link string) bool {
	if os.Getenv(NoBrowserEnv) == "1" || !strings.HasPrefix(link, "http") {
		return false
	}
	var cmd *exec.Cmd
	switch runtime.GOOS {
	case "darwin":
		if os.Getenv("SSH_CONNECTION") != "" {
			return false
		}
		cmd = exec.Command("open", link)
	case "windows":
		cmd = exec.Command("rundll32", "url.dll,FileProtocolHandler", link)
	default:
		if os.Getenv("DISPLAY") == "" && os.Getenv("WAYLAND_DISPLAY") == "" {
			return false
		}
		cmd = exec.Command("xdg-open", link)
	}
	cmd.Stdout, cmd.Stderr = nil, nil
	return cmd.Start() == nil
}

func signout(ctx context.Context, args []string, stdout io.Writer) error {
	fs := flag.NewFlagSet("signout", flag.ContinueOnError)
	fs.SetOutput(io.Discard)
	local := fs.Bool("local", false, "forget the sign-in on this device only, without telling the hub")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if fs.NArg() > 0 {
		return fmt.Errorf("unexpected argument %q", fs.Arg(0))
	}
	dev, err := state.Load()
	if errors.Is(err, state.ErrNotSignedIn) {
		fmt.Fprintln(stdout, "This device is not signed in.")
		_ = keystore.Delete("")
		return nil
	}
	if err != nil {
		return err
	}
	where := keystore.Describe(dev.KeyStore)
	// Issue #934: say "signed out" only when the hub no longer accepts the
	// key. Anything that keeps palaia from telling the hub changes nothing
	// here, so the person can try again, or revoke the key in the dashboard
	// and then forget the sign-in with --local.
	retry := fmt.Sprintf("Nothing was changed on this device, and your hub still accepts its key. "+
		"Run `palaia signout` again once that works, or remove %q under Devices in your dashboard "+
		"and then run `palaia signout --local`", dev.Name)
	if *local {
		if err := forget(dev); err != nil {
			return err
		}
		fmt.Fprintf(stdout, "This device forgot its sign-in to %s and its key. Your hub was not told: "+
			"remove %q under Devices in your dashboard if you have not done so.\n", dev.Hub, dev.Name)
		return nil
	}
	key, err := loadKey(dev.Hub, dev.KeyStore)
	if errors.Is(err, keystore.ErrNotFound) {
		// The key is gone from this device already: the hub cannot be told
		// with it, and there is nothing left to retry with.
		if err := forget(dev); err != nil {
			return err
		}
		return fmt.Errorf("this device's key was no longer in %s, so your hub could not be told and "+
			"may still accept it. The sign-in is removed from this device; remove %q under Devices "+
			"in your dashboard to revoke the key", where, dev.Name)
	}
	if err != nil {
		return fmt.Errorf("cannot read this device's key from %s (%v). %s", where, err, retry)
	}
	c, err := hub.New(dev.Hub, key)
	if err != nil {
		return fmt.Errorf("%v. %s", err, retry)
	}
	if err := c.SignOut(ctx); err != nil && !alreadyRevoked(err) {
		return fmt.Errorf("your hub could not be told (%v). %s", err, retry)
	}
	if err := forget(dev); err != nil {
		return fmt.Errorf("your hub no longer accepts this device's key, but %v", err)
	}
	fmt.Fprintf(stdout, "This device is signed out of %s and its key is removed.\n", dev.Hub)
	return nil
}

// alreadyRevoked: the hub itself answered that it does not know the key
// (its own refusal, not a 401 from something in between).
func alreadyRevoked(err error) bool {
	var apiErr *hub.APIError
	return errors.As(err, &apiErr) && apiErr.Status == 401 && apiErr.Code == "unauthenticated"
}

// forget removes the key from where it is kept and the sign-in record.
func forget(dev *state.Device) error {
	if err := deleteKey(dev.Hub, dev.KeyStore); err != nil {
		return fmt.Errorf("cannot remove the device key from %s: %w", keystore.Describe(dev.KeyStore), err)
	}
	return state.Clear()
}

func status(ctx context.Context, args []string, stdout io.Writer) error {
	if len(args) > 0 {
		return fmt.Errorf("unexpected argument %q", args[0])
	}
	dev, c, err := signedIn()
	if err != nil {
		return err
	}
	fmt.Fprintf(stdout, "Hub:     %s\n", dev.Hub)
	fmt.Fprintf(stdout, "Device:  %s (%s, %s)\n", dev.Name, dev.Platform, dev.ID)
	fmt.Fprintf(stdout, "Key:     kept in %s\n", keystore.Describe(dev.KeyStore))
	cfg, err := c.Config(ctx)
	if err != nil {
		return err
	}
	if len(cfg.Credentials) == 0 {
		fmt.Fprintln(stdout, "\nNo credential is given to this device yet. Choose this device on a credential in your dashboard.")
		return nil
	}
	fmt.Fprintln(stdout, "\nCredentials this device may use:")
	for _, cr := range cfg.Credentials {
		fmt.Fprintf(stdout, "  %s", cr.Name)
		if cr.Purpose != "" {
			fmt.Fprintf(stdout, " — %s", cr.Purpose)
		}
		fmt.Fprintf(stdout, "\n    hosts: %s\n", strings.Join(cr.Hosts, ", "))
		if len(cr.Env) > 0 {
			names := make([]string, 0, len(cr.Env))
			for n := range cr.Env {
				names = append(names, n)
			}
			sortStrings(names)
			fmt.Fprintf(stdout, "    environment: %s\n", strings.Join(names, ", "))
		}
	}
	if ca, _, err := devca.LoadOrCreate(cfg.InterceptHosts); err == nil {
		for _, fp := range ca.Fingerprints() {
			fmt.Fprintf(stdout, "\nDevice certificate (SHA-256): %s\n", fp)
		}
	}
	return nil
}

func runCmd(ctx context.Context, args []string, stderr io.Writer) int {
	if len(args) > 0 && args[0] == "--" {
		args = args[1:]
	}
	_, c, err := signedIn()
	if err != nil {
		fmt.Fprintf(stderr, "palaia: %v\n", err)
		return run.ExitSetupFailed
	}
	r := &run.Runner{Hub: c, Stderr: stderr}
	code, err := r.Run(ctx, args)
	if err != nil {
		fmt.Fprintf(stderr, "palaia: %v\n", err)
	}
	return code
}

// stdin is what `palaia agents` reads answers and hook input from; a
// variable so tests can type answers.
var stdin io.Reader = os.Stdin

func agentsEnv(stdout, stderr io.Writer) *agents.Env {
	return &agents.Env{
		Stdin: stdin, Stdout: stdout, Stderr: stderr,
		Interactive: isTerminal(stdin),
		// One read of the sign-in gives the client and the identity it is
		// checked against (issue #1269): a sign-in elsewhere between two
		// reads could otherwise pair one hub's client with another's state.
		Connect: func() (*agents.Session, error) {
			dev, c, err := signedIn()
			if errors.Is(err, errNotSignedIn) {
				return nil, agents.ErrNotSignedIn
			}
			if err != nil {
				return nil, err
			}
			return &agents.Session{Hub: c, HubURL: dev.Hub, Device: dev.ID}, nil
		},
		Identity: func() (string, string, error) {
			dev, err := state.Load()
			if errors.Is(err, state.ErrNotSignedIn) {
				return "", "", agents.ErrNotSignedIn
			}
			if err != nil {
				return "", "", err
			}
			return dev.Hub, dev.ID, nil
		},
		Program: programPath(),
	}
}

// isTerminal reports whether r is a terminal a person types into.
func isTerminal(r io.Reader) bool {
	f, ok := r.(*os.File)
	return ok && isTerminalFile(f)
}

// programPath is the path hook commands name: the one on PATH when it is
// this program (it stays the same across updates that replace the file
// behind it), else where this program runs from.
func programPath() string {
	self, err := os.Executable()
	if err != nil {
		return ""
	}
	if onPath, err := exec.LookPath("palaia"); err == nil {
		if abs, err := filepath.Abs(onPath); err == nil {
			a, aerr := os.Stat(abs)
			b, berr := os.Stat(self)
			if aerr == nil && berr == nil && os.SameFile(a, b) {
				return abs
			}
		}
	}
	return self
}

func orDefault(v, def string) string {
	if v != "" {
		return v
	}
	return def
}
