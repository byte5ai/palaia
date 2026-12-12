//go:build linux || freebsd || openbsd || netbsd

package run

import (
	"errors"
	"os"
	"path/filepath"
)

// The bundle files Go's own crypto/x509 looks for, in the same order.
var certFiles = []string{
	"/etc/ssl/certs/ca-certificates.crt",                // Debian/Ubuntu/Gentoo etc.
	"/etc/pki/tls/certs/ca-bundle.crt",                  // Fedora/RHEL 6
	"/etc/ssl/ca-bundle.pem",                            // OpenSUSE
	"/etc/pki/tls/cacert.pem",                           // OpenELEC
	"/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem", // CentOS/RHEL 7
	"/etc/ssl/cert.pem",                                 // Alpine, BSDs
}

var certDirs = []string{"/etc/ssl/certs", "/etc/pki/tls/certs"}

func platformRoots() ([]byte, error) {
	for _, f := range certFiles {
		if raw, err := os.ReadFile(f); err == nil && hasCert(raw) {
			return raw, nil
		}
	}
	var parts [][]byte
	for _, d := range certDirs {
		entries, _ := os.ReadDir(d)
		for _, e := range entries {
			if raw, err := os.ReadFile(filepath.Join(d, e.Name())); err == nil && hasCert(raw) {
				parts = append(parts, raw)
			}
		}
		if len(parts) > 0 {
			return joinPEM(parts...), nil
		}
	}
	return nil, errors.New("found no certificate bundle in /etc/ssl or /etc/pki")
}
