package run

import (
	"bytes"
	"crypto/x509"
	"encoding/pem"
	"errors"
	"os"
)

// SystemRootsPEM returns the trust anchors programs on this device trust
// today, as PEM. When the person already points SSL_CERT_FILE at a bundle
// (a company CA, for instance), that bundle is what their programs use, so
// it is the base here too.
func SystemRootsPEM() ([]byte, error) {
	if p := os.Getenv("SSL_CERT_FILE"); p != "" {
		if raw, err := os.ReadFile(p); err == nil && hasCert(raw) {
			return raw, nil
		}
	}
	raw, err := platformRoots()
	if err != nil {
		return nil, err
	}
	if !hasCert(raw) {
		return nil, errors.New("found no trusted certificates on this device")
	}
	return raw, nil
}

func hasCert(raw []byte) bool {
	for {
		var b *pem.Block
		b, raw = pem.Decode(raw)
		if b == nil {
			return false
		}
		if b.Type == "CERTIFICATE" {
			if _, err := x509.ParseCertificate(b.Bytes); err == nil {
				return true
			}
		}
	}
}

func joinPEM(parts ...[]byte) []byte {
	var buf bytes.Buffer
	for _, p := range parts {
		buf.Write(bytes.TrimRight(p, "\n"))
		buf.WriteByte('\n')
	}
	return buf.Bytes()
}
