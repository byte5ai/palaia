//go:build darwin

package run

import (
	"os"
	"os/exec"
)

// macOS keeps its roots in the system keychain. /etc/ssl/cert.pem is the
// bundle Apple ships for LibreSSL (and so for /usr/bin/curl); the keychain
// export is the fallback.
func platformRoots() ([]byte, error) {
	if raw, err := os.ReadFile("/etc/ssl/cert.pem"); err == nil && hasCert(raw) {
		return raw, nil
	}
	return exec.Command("/usr/bin/security", "find-certificate", "-a", "-p",
		"/System/Library/Keychains/SystemRootCertificates.keychain").Output()
}
