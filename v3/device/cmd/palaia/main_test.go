package main

import (
	"bufio"
	"bytes"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
)

// These tests run the built `palaia` binary against the fake hub.

var bin string

func TestMain(m *testing.M) {
	dir, err := os.MkdirTemp("", "palaia-bin-")
	if err != nil {
		panic(err)
	}
	bin = filepath.Join(dir, "palaia")
	if runtime.GOOS == "windows" {
		bin += ".exe"
	}
	if out, err := exec.Command("go", "build", "-o", bin, ".").CombinedOutput(); err != nil {
		panic(string(out))
	}
	code := m.Run()
	_ = os.RemoveAll(dir)
	os.Exit(code)
}

type dev struct {
	cfg string
	env []string
}

func newDev(t *testing.T) *dev {
	home := t.TempDir()
	d := &dev{cfg: filepath.Join(home, "cfg")}
	for _, k := range []string{"PATH", "Path", "SYSTEMROOT", "SystemRoot", "TEMP", "TMP", "COMSPEC", "PATHEXT"} {
		if v, ok := os.LookupEnv(k); ok {
			d.env = append(d.env, k+"="+v)
		}
	}
	d.env = append(d.env, "HOME="+home, "APPDATA="+home, "PALAIA_DEVICE_DIR="+d.cfg,
		"PALAIA_KEYSTORE=file", "PALAIA_NO_BROWSER=1")
	return d
}

func (d *dev) palaia(args ...string) *exec.Cmd {
	c := exec.Command(bin, args...)
	c.Env = d.env
	return c
}

func (d *dev) out(t *testing.T, args ...string) (string, int) {
	t.Helper()
	var buf bytes.Buffer
	c := d.palaia(args...)
	c.Stdout, c.Stderr = &buf, &buf
	_ = c.Run()
	return buf.String(), c.ProcessState.ExitCode()
}

var codeRE = regexp.MustCompile(`(?:enter|confirm) the code ([A-Z0-9]{4}-[A-Z0-9]{4})`)

// signin signs in; approve false denies the code instead.
func (d *dev) signin(t *testing.T, h *fakehub.Hub, approve bool) (string, int) {
	t.Helper()
	c := d.palaia("signin", "--hub", h.URL())
	pipe, _ := c.StdoutPipe()
	var errBuf bytes.Buffer
	c.Stderr = &errBuf
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	var all strings.Builder
	sc := bufio.NewScanner(pipe)
	for sc.Scan() {
		all.WriteString(sc.Text() + "\n")
		if m := codeRE.FindStringSubmatch(sc.Text()); m != nil {
			if approve {
				h.Approve(m[1])
			} else {
				h.Deny(m[1])
			}
		}
	}
	_ = c.Wait()
	return all.String() + errBuf.String(), c.ProcessState.ExitCode()
}

func hubWithCredential(t *testing.T) *fakehub.Hub {
	h := fakehub.New()
	t.Cleanup(h.Close)
	h.Credentials = []fakehub.Credential{{Name: "higgsfield-api", Purpose: "images", Hosts: []string{"api.higgsfield.ai"},
		Env: map[string]string{"HF_KEY": "palaia-higgsfield-api:palaia"}, KeyID: "kid-canary", Secret: "secret-canary"}}
	return h
}

func TestSigninStatusSignout(t *testing.T) {
	h := hubWithCredential(t)
	d := newDev(t)
	out, code := d.signin(t, h, true)
	if code != 0 || !strings.Contains(out, "This device is signed in to "+h.URL()) {
		t.Fatalf("signin %d:\n%s", code, out)
	}
	out, code = d.out(t, "status")
	for _, want := range []string{h.URL(), "higgsfield-api — images", "hosts: api.higgsfield.ai", "environment: HF_KEY"} {
		if !strings.Contains(out, want) {
			t.Errorf("status lacks %q:\n%s", want, out)
		}
	}
	if code != 0 || strings.Contains(out, "secret-canary") || strings.Contains(out, "pld_") {
		t.Errorf("status %d shows a secret:\n%s", code, out)
	}
	// Signing in again while signed in changes nothing.
	out, code = d.out(t, "signin", "--hub", h.URL())
	if code != 0 || !strings.Contains(out, "already signed in") {
		t.Errorf("second signin %d:\n%s", code, out)
	}
	key, err := os.ReadFile(filepath.Join(d.cfg, "device-key"))
	if err != nil || !strings.HasPrefix(string(key), "pld_") {
		t.Fatalf("device key file: %q %v", key, err)
	}
	if runtime.GOOS != "windows" {
		info, _ := os.Stat(filepath.Join(d.cfg, "device-key"))
		if info.Mode().Perm() != 0o600 {
			t.Errorf("device-key mode %v", info.Mode())
		}
	}
	out, code = d.out(t, "signout")
	if code != 0 || !strings.Contains(out, "signed out") {
		t.Fatalf("signout %d:\n%s", code, out)
	}
	// The hub revoked the key, and nothing of it is left on the device.
	if _, err := os.Stat(filepath.Join(d.cfg, "device-key")); !os.IsNotExist(err) {
		t.Error("device key file left behind")
	}
	if _, err := os.Stat(filepath.Join(d.cfg, "ca-key.pem")); !os.IsNotExist(err) {
		t.Error("CA key left behind")
	}
	if _, code := d.out(t, "status"); code == 0 {
		t.Error("status works after signout")
	}
}

func TestSignoutRevokesTheKeyOnTheHub(t *testing.T) {
	h := hubWithCredential(t)
	d := newDev(t)
	if out, code := d.signin(t, h, true); code != 0 {
		t.Fatal(out)
	}
	key, _ := os.ReadFile(filepath.Join(d.cfg, "device-key"))
	if _, code := d.out(t, "signout"); code != 0 {
		t.Fatal("signout failed")
	}
	// Put the old key back: the hub must refuse it now.
	if err := os.WriteFile(filepath.Join(d.cfg, "device-key"), key, 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(d.cfg, "device.json"), []byte(`{"hub":"`+h.URL()+`","key_store":"file"}`), 0o600); err != nil {
		t.Fatal(err)
	}
	out, code := d.out(t, "status")
	if code == 0 || !strings.Contains(out, "401") {
		t.Errorf("a signed-out key still works: %d\n%s", code, out)
	}
}

// A hub that knows no trusted address of its dashboard sends no link
// (issue #940): the device says where to confirm the code instead of
// printing or opening an empty or made-up address.
func TestSigninWithoutAConfirmLinkPointsToTheDashboard(t *testing.T) {
	h := hubWithCredential(t)
	h.WithoutConfirmLink()
	d := newDev(t)
	out, code := d.signin(t, h, true)
	if code != 0 || !strings.Contains(out, "Settings › Devices and confirm the code") {
		t.Fatalf("signin %d:\n%s", code, out)
	}
	if strings.Contains(out, "open this page") || strings.Contains(out, "Or open  and") {
		t.Errorf("an empty link was shown:\n%s", out)
	}
}

// Issue #934: `palaia signout` says the device is signed out only when the
// hub no longer accepts its key. Whatever keeps it from telling the hub
// leaves everything in place, so a retry or --local after removing the
// device in the dashboard can finish the job.
func TestSignoutNeverClaimsARevocationThatDidNotHappen(t *testing.T) {
	keyFile := func(d *dev) string { return filepath.Join(d.cfg, "device-key") }
	signedInTo := func(t *testing.T) (*dev, *fakehub.Hub, string) {
		h := hubWithCredential(t)
		d := newDev(t)
		if out, code := d.signin(t, h, true); code != 0 {
			t.Fatal(out)
		}
		key, err := os.ReadFile(keyFile(d))
		if err != nil {
			t.Fatal(err)
		}
		return d, h, strings.TrimSpace(string(key))
	}
	unchanged := func(t *testing.T, d *dev, h *fakehub.Hub, key, out string, code int) {
		t.Helper()
		if code == 0 || strings.Contains(out, "is signed out") || !strings.Contains(out, "still accepts") {
			t.Errorf("exit %d, claimed or unclear:\n%s", code, out)
		}
		if _, err := os.Stat(filepath.Join(d.cfg, "device.json")); err != nil {
			t.Errorf("the sign-in record is gone: %v", err)
		}
		if h != nil && !h.Active(key) {
			t.Error("the hub revoked the key after all")
		}
	}

	t.Run("hub unreachable", func(t *testing.T) {
		d, h, key := signedInTo(t)
		h.Close()
		out, code := d.out(t, "signout")
		unchanged(t, d, nil, key, out, code)
		if _, err := os.Stat(keyFile(d)); err != nil {
			t.Errorf("the key was removed although the hub was not told: %v", err)
		}
	})

	t.Run("a 401 from something other than the hub", func(t *testing.T) {
		d, h, key := signedInTo(t)
		stranger := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			http.Error(w, "proxy authentication required", http.StatusUnauthorized)
		}))
		t.Cleanup(stranger.Close)
		record := `{"hub":"` + stranger.URL + `","name":"laptop","key_store":"file"}`
		if err := os.WriteFile(filepath.Join(d.cfg, "device.json"), []byte(record), 0o600); err != nil {
			t.Fatal(err)
		}
		out, code := d.out(t, "signout")
		unchanged(t, d, h, key, out, code)
	})

	t.Run("key already gone", func(t *testing.T) {
		d, h, key := signedInTo(t)
		if err := os.Remove(keyFile(d)); err != nil {
			t.Fatal(err)
		}
		out, code := d.out(t, "signout")
		if code == 0 || !strings.Contains(out, "may still accept it") || !strings.Contains(out, "under Devices") {
			t.Errorf("exit %d:\n%s", code, out)
		}
		if !h.Active(key) {
			t.Error("the fake hub revoked a key it was never sent")
		}
	})
}

func TestADeniedSigninStoresNothing(t *testing.T) {
	h := hubWithCredential(t)
	d := newDev(t)
	out, code := d.signin(t, h, false)
	if code == 0 || !strings.Contains(out, "denied") {
		t.Fatalf("%d\n%s", code, out)
	}
	if _, err := os.Stat(filepath.Join(d.cfg, "device-key")); !os.IsNotExist(err) {
		t.Error("a key was stored")
	}
}

func signedIn(t *testing.T) *dev {
	h := hubWithCredential(t)
	d := newDev(t)
	if out, code := d.signin(t, h, true); code != 0 {
		t.Fatal(out)
	}
	return d
}

func shell(script string) []string {
	if runtime.GOOS == "windows" {
		return []string{"cmd", "/c", script}
	}
	return []string{"sh", "-c", script}
}

func TestRunReturnsTheChildsExitCode(t *testing.T) {
	d := signedIn(t)
	for _, want := range []int{0, 3, 42} {
		_, code := d.out(t, append([]string{"run", "--"}, shell(fmt.Sprintf("exit %d", want))...)...)
		if code != want {
			t.Errorf("exit %d, want %d", code, want)
		}
	}
	out, code := d.out(t, "run", "--", "palaia-no-such-command-xyz")
	if code != 127 || !strings.Contains(out, "cannot run") {
		t.Errorf("missing command: %d %s", code, out)
	}
	out, code = d.out(t, "run")
	if code != 125 || !strings.Contains(out, "no command") {
		t.Errorf("no command: %d %s", code, out)
	}
}

func TestVersion(t *testing.T) {
	out, code := newDev(t).out(t, "version")
	if code != 0 || !strings.HasPrefix(out, "palaia dev ("+runtime.GOOS+"-"+runtime.GOARCH+")") {
		t.Errorf("%d %q", code, out)
	}
}

// The AI apps run `palaia agents hook briefing` at every session start, on
// computers where nothing is set up or signed in too: it must stay silent
// and never fail the session.
func TestAgentsBriefingHookIsSilentWithoutSetup(t *testing.T) {
	d := newDev(t)
	c := d.palaia("agents", "hook", "briefing", "--app", "codex")
	c.Stdin = strings.NewReader(`{"cwd": "/"}`)
	var out bytes.Buffer
	c.Stdout, c.Stderr = &out, &out
	if err := c.Run(); err != nil || out.Len() != 0 {
		t.Errorf("err %v, output %q", err, out.String())
	}
	if out, code := d.out(t, "agents"); code != 2 || !strings.Contains(out, "palaia agents setup") {
		t.Errorf("usage: exit %d\n%s", code, out)
	}
	if out, code := d.out(t, "agents", "hook", "h-unknown"); code != 0 || !strings.Contains(out, "nothing was run") {
		t.Errorf("unknown hook: exit %d\n%s", code, out)
	}
}
