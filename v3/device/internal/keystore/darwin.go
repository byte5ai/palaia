//go:build darwin

package keystore

import (
	"bytes"
	"errors"
	"fmt"
	"os/exec"
	"strings"
)

// The macOS Keychain through /usr/bin/security, which ships with every macOS.
// The secret never goes on a command line (where `ps` could show it): it is
// written to `security -i`, which reads commands from stdin.
type darwinKeychain struct{}

func init() { osKeychain = darwinKeychain{} }

const securityBin = "/usr/bin/security"

func (darwinKeychain) available() bool {
	_, err := exec.LookPath(securityBin)
	return err == nil
}

func (darwinKeychain) describe() string { return "the macOS Keychain" }

func quote(s string) string {
	// security -i splits like a shell: double quotes, with \ and " escaped.
	return `"` + strings.NewReplacer(`\`, `\\`, `"`, `\"`).Replace(s) + `"`
}

func (darwinKeychain) set(account, secret string) error {
	cmd := exec.Command(securityBin, "-i")
	cmd.Stdin = strings.NewReader(fmt.Sprintf("add-generic-password -U -s %s -a %s -w %s\n",
		quote(service), quote(account), quote(secret)))
	var out bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &out
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("%v: %s", err, strings.TrimSpace(out.String()))
	}
	// security -i exits 0 even when a command fails; it prints the failure.
	if strings.Contains(out.String(), "error") {
		return errors.New(strings.TrimSpace(out.String()))
	}
	return nil
}

func (darwinKeychain) get(account string) (string, error) {
	out, err := exec.Command(securityBin, "find-generic-password", "-s", service, "-a", account, "-w").Output()
	if err != nil {
		var exit *exec.ExitError
		if errors.As(err, &exit) && exit.ExitCode() == 44 {
			return "", ErrNotFound
		}
		return "", err
	}
	return strings.TrimSpace(string(out)), nil
}

func (darwinKeychain) del(account string) error {
	err := exec.Command(securityBin, "delete-generic-password", "-s", service, "-a", account).Run()
	var exit *exec.ExitError
	if errors.As(err, &exit) && exit.ExitCode() == 44 {
		return ErrNotFound
	}
	return err
}
