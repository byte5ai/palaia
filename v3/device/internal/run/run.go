package run

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"

	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/helper"
	"github.com/byte5ai/palaia/v3/device/internal/hub"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// Exit codes palaia itself uses, as env(1) and shells do.
const (
	ExitSetupFailed = 125 // palaia could not prepare the run
	ExitNotRunnable = 126 // the command exists but cannot run
	ExitNotFound    = 127 // the command does not exist
)

// Runner holds what one `palaia run` needs.
type Runner struct {
	Hub    *hub.Client
	Stderr io.Writer
	// BeforeStart, when set, is called with the child's environment and
	// trust files; tests use it to look at them.
	BeforeStart func(env []string, files Files)
}

// SetupError is a failure before the child started.
type SetupError struct{ Err error }

func (e *SetupError) Error() string { return e.Err.Error() }
func (e *SetupError) Unwrap() error { return e.Err }

// testDial is nil (the helper dials normally) except in the e2e suite's
// build (dial_e2etest.go).
var testDial func(ctx context.Context, network, addr string) (net.Conn, error)

// Run starts args[0] with args[1:] and returns its exit code.
func (r *Runner) Run(ctx context.Context, args []string) (int, error) {
	if len(args) == 0 {
		return ExitSetupFailed, &SetupError{errors.New("no command given: palaia run -- <command> [arguments]")}
	}
	cfg, err := r.Hub.Config(ctx)
	if err != nil {
		var apiErr *hub.APIError
		if errors.As(err, &apiErr) && apiErr.Status == 401 {
			err = fmt.Errorf("your hub no longer accepts this device's key (it may have been removed in the dashboard); run `palaia signin` again: %w", err)
		}
		return ExitSetupFailed, &SetupError{err}
	}
	ca, _, err := devca.LoadOrCreate(cfg.InterceptHosts)
	if err != nil {
		return ExitSetupFailed, &SetupError{fmt.Errorf("cannot prepare the device certificate: %w", err)}
	}
	roots, err := SystemRootsPEM()
	if err != nil {
		return ExitSetupFailed, &SetupError{err}
	}
	tokenBytes := make([]byte, 24)
	if _, err := rand.Read(tokenBytes); err != nil {
		return ExitSetupFailed, &SetupError{err}
	}
	h := &helper.Helper{
		Dial:  testDial,
		CA:    ca,
		Hub:   r.Hub,
		Token: hex.EncodeToString(tokenBytes),
		Log:   log.New(r.Stderr, "", 0),
	}
	if err := h.Start(); err != nil {
		return ExitSetupFailed, &SetupError{err}
	}
	defer h.Close()

	dir, files, err := writeRunFiles(roots, ca.CertPEM)
	if dir != "" {
		defer os.RemoveAll(dir)
	}
	if err != nil {
		return ExitSetupFailed, &SetupError{err}
	}
	env, skipped := ChildEnv(os.Environ(), h.URL(), files, cfg.Credentials)
	for _, name := range skipped {
		fmt.Fprintf(r.Stderr, "palaia: %s is not set for this program: palaia needs that variable itself. "+
			"Give the credential another variable name in your dashboard.\n", name)
	}
	if r.BeforeStart != nil {
		r.BeforeStart(env, files)
	}
	path, err := lookPath(args[0], env)
	if err != nil {
		code := ExitNotFound
		if errors.Is(err, os.ErrPermission) {
			code = ExitNotRunnable
		}
		return code, &SetupError{fmt.Errorf("cannot run %s: %w", args[0], err)}
	}
	cmd := exec.Command(path, args[1:]...)
	cmd.Args[0] = args[0]
	cmd.Env = env
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	stop := relaySignals(cmd)
	defer stop()
	if err := cmd.Start(); err != nil {
		code := ExitNotRunnable
		if errors.Is(err, exec.ErrNotFound) || errors.Is(err, os.ErrNotExist) {
			code = ExitNotFound
		}
		return code, &SetupError{fmt.Errorf("cannot run %s: %w", args[0], err)}
	}
	started(cmd)
	err = cmd.Wait()
	return exitCode(cmd, err), nil
}

// writeRunFiles creates the run's own folder and in it the trust files and,
// on Windows, the CURL_HOME .curlrc (which repeats the person's own curlrc,
// credentials included). The folder is readable only by the user from the
// moment it exists (state.MkdirTemp) and every file is written so too
// (state.WriteFileAtomic), whatever the system's temporary folder allows:
// nobody else may read them or swap the trust bundle. The caller removes
// dir, which is set as soon as it exists.
func writeRunFiles(roots, caPEM []byte) (string, Files, error) {
	dir, err := state.MkdirTemp("palaia-run-")
	if err != nil {
		return "", Files{}, fmt.Errorf("cannot create a folder for this run: %w", err)
	}
	files := Files{Bundle: filepath.Join(dir, "trust-bundle.pem"), CA: filepath.Join(dir, "palaia-ca.pem")}
	if err := state.WriteFileAtomic(files.Bundle, joinPEM(roots, caPEM), 0o600); err != nil {
		return dir, files, err
	}
	if err := state.WriteFileAtomic(files.CA, caPEM, 0o600); err != nil {
		return dir, files, err
	}
	if runtime.GOOS == "windows" {
		files.CurlHome = dir
		exeDir := ""
		if p, err := exec.LookPath("curl"); err == nil {
			exeDir = filepath.Dir(p)
		}
		finder := curlrcFinder{getenv: os.Getenv, exists: fileExists, exeDir: exeDir, windows: true}
		if err := writeCurlHome(dir, files.Bundle, finder); err != nil {
			return dir, files, fmt.Errorf("cannot prepare curl's settings for this run: %w", err)
		}
	}
	return dir, files, nil
}

func fileExists(p string) bool {
	f, err := os.Open(p)
	if err != nil {
		return false
	}
	_ = f.Close()
	return true
}

// lookPath finds the command on the child's PATH.
func lookPath(name string, env []string) (string, error) {
	if filepath.Base(name) != name {
		return name, nil
	}
	for _, kv := range env {
		if len(kv) > 5 && (kv[:5] == "PATH=" || kv[:5] == "Path=") {
			old := os.Getenv("PATH")
			_ = os.Setenv("PATH", kv[5:])
			p, err := exec.LookPath(name)
			_ = os.Setenv("PATH", old)
			return p, err
		}
	}
	return exec.LookPath(name)
}
