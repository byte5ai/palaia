// Package devca is the device's own certificate authority. It signs the
// certificates the local helper shows for hosts that have a credential. The
// CA carries X.509 name constraints that permit exactly those host names and
// no IP address, so even a stolen CA key cannot vouch for any other site. It
// is trusted only by programs started through `palaia run`, never
// system-wide.
package devca

import (
	"crypto"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"math/big"
	"net"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

const (
	caValidity   = 365 * 24 * time.Hour
	leafValidity = 7 * 24 * time.Hour
	// renewBefore: a CA this close to its end is replaced at the next run.
	renewBefore = 30 * 24 * time.Hour
)

// CA is a loaded device CA.
type CA struct {
	Cert    *x509.Certificate
	CertPEM []byte
	key     crypto.Signer
	Hosts   []string
	// CRLURL, when set, goes into every leaf as its CRL distribution point.
	// The helper serves an empty CRL there (see CRL), because Windows'
	// Schannel, as curl drives it with a CA file, insists on knowing the
	// revocation status of each certificate in the chain.
	CRLURL string

	mu     sync.Mutex
	leaves map[string]*tls.Certificate
}

type meta struct {
	Hosts []string `json:"hosts"`
}

// NormalizeHosts lowercases, trims a trailing dot, drops empties and
// duplicates, and sorts.
func NormalizeHosts(hosts []string) []string {
	out := make([]string, 0, len(hosts))
	for _, h := range hosts {
		h = strings.TrimSuffix(strings.ToLower(strings.TrimSpace(h)), ".")
		if h != "" && !slices.Contains(out, h) {
			out = append(out, h)
		}
	}
	slices.Sort(out)
	return out
}

// LoadOrCreate returns the CA for exactly these hosts from the config
// folder, creating a new one when there is none, its host set differs, it
// is unreadable, or it nears its end. The key file is 0600.
func LoadOrCreate(hosts []string) (*CA, bool, error) {
	hosts = NormalizeHosts(hosts)
	dir, err := state.Dir(true)
	if err != nil {
		return nil, false, err
	}
	if ca, err := load(dir); err == nil && slices.Equal(ca.Hosts, hosts) &&
		time.Until(ca.Cert.NotAfter) > renewBefore {
		return ca, false, nil
	}
	ca, err := create(hosts, time.Now())
	if err != nil {
		return nil, false, err
	}
	if err := ca.save(dir); err != nil {
		return nil, false, err
	}
	return ca, true, nil
}

func load(dir string) (*CA, error) {
	certPEM, err := os.ReadFile(filepath.Join(dir, "ca.pem"))
	if err != nil {
		return nil, err
	}
	keyPEM, err := os.ReadFile(filepath.Join(dir, "ca-key.pem"))
	if err != nil {
		return nil, err
	}
	rawMeta, err := os.ReadFile(filepath.Join(dir, "ca.json"))
	if err != nil {
		return nil, err
	}
	var m meta
	if err := json.Unmarshal(rawMeta, &m); err != nil {
		return nil, err
	}
	pair, err := tls.X509KeyPair(certPEM, keyPEM)
	if err != nil {
		return nil, err
	}
	cert, err := x509.ParseCertificate(pair.Certificate[0])
	if err != nil {
		return nil, err
	}
	signer, ok := pair.PrivateKey.(crypto.Signer)
	if !ok {
		return nil, errors.New("CA key cannot sign")
	}
	// The stored host list must be what the certificate itself constrains.
	if !slices.Equal(NormalizeHosts(cert.PermittedDNSDomains), NormalizeHosts(m.Hosts)) {
		return nil, errors.New("CA host list does not match its certificate")
	}
	return &CA{Cert: cert, CertPEM: certPEM, key: signer, Hosts: NormalizeHosts(m.Hosts), leaves: map[string]*tls.Certificate{}}, nil
}

func serial() (*big.Int, error) {
	return rand.Int(rand.Reader, new(big.Int).Lsh(big.NewInt(1), 127))
}

func create(hosts []string, now time.Time) (*CA, error) {
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, err
	}
	sn, err := serial()
	if err != nil {
		return nil, err
	}
	name, _ := os.Hostname()
	tmpl := &x509.Certificate{
		SerialNumber: sn,
		Subject: pkix.Name{
			Organization: []string{"palaia"},
			CommonName:   "palaia device CA " + name,
		},
		NotBefore:             now.Add(-time.Hour),
		NotAfter:              now.Add(caValidity),
		KeyUsage:              x509.KeyUsageCertSign | x509.KeyUsageCRLSign,
		BasicConstraintsValid: true,
		IsCA:                  true,
		MaxPathLen:            0,
		MaxPathLenZero:        true,
		// Exactly the bound hosts, and no IP address at all.
		PermittedDNSDomainsCritical: true,
		PermittedDNSDomains:         hosts,
		ExcludedIPRanges: []*net.IPNet{
			{IP: net.IPv4zero.To4(), Mask: net.CIDRMask(0, 32)},
			{IP: net.IPv6zero, Mask: net.CIDRMask(0, 128)},
		},
	}
	if len(hosts) == 0 {
		// A CA without any permitted name must vouch for nothing: an
		// empty PermittedDNSDomains would mean "no DNS constraint".
		tmpl.PermittedDNSDomains = nil
		tmpl.ExcludedDNSDomains = []string{""}
	}
	der, err := x509.CreateCertificate(rand.Reader, tmpl, tmpl, key.Public(), key)
	if err != nil {
		return nil, err
	}
	cert, err := x509.ParseCertificate(der)
	if err != nil {
		return nil, err
	}
	return &CA{
		Cert:    cert,
		CertPEM: pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}),
		key:     key,
		Hosts:   hosts,
		leaves:  map[string]*tls.Certificate{},
	}, nil
}

func (ca *CA) save(dir string) error {
	der, err := x509.MarshalPKCS8PrivateKey(ca.key)
	if err != nil {
		return err
	}
	keyPEM := pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: der})
	rawMeta, err := json.Marshal(meta{Hosts: ca.Hosts})
	if err != nil {
		return err
	}
	if err := state.WriteFileAtomic(filepath.Join(dir, "ca-key.pem"), keyPEM, 0o600); err != nil {
		return err
	}
	if err := state.WriteFileAtomic(filepath.Join(dir, "ca.pem"), ca.CertPEM, 0o644); err != nil {
		return err
	}
	return state.WriteFileAtomic(filepath.Join(dir, "ca.json"), rawMeta, 0o644)
}

// Fingerprint is the SHA-256 of the CA certificate, for `palaia status`.
func (ca *CA) Fingerprint() string {
	sum := sha256.Sum256(ca.Cert.Raw)
	return fmt.Sprintf("%X", sum[:])
}

// Covers reports whether host is one of the CA's hosts.
func (ca *CA) Covers(host string) bool {
	hs := NormalizeHosts([]string{host})
	return len(hs) == 1 && slices.Contains(ca.Hosts, hs[0])
}

// Leaf returns (and caches) a server certificate for host. It refuses hosts
// the CA does not cover: the clients would reject such a certificate anyway.
func (ca *CA) Leaf(host string) (*tls.Certificate, error) {
	hs := NormalizeHosts([]string{host})
	if len(hs) != 1 || !ca.Covers(hs[0]) {
		return nil, fmt.Errorf("no certificate for %q: it has no credential", host)
	}
	host = hs[0]
	ca.mu.Lock()
	defer ca.mu.Unlock()
	if c, ok := ca.leaves[host]; ok && time.Until(c.Leaf.NotAfter) > time.Hour {
		return c, nil
	}
	c, err := ca.Sign(host, time.Now())
	if err != nil {
		return nil, err
	}
	ca.leaves[host] = c
	return c, nil
}

// Sign issues a leaf for any name, without the Covers check. The helper
// only calls it through Leaf; tests use it to forge a certificate for a
// host outside the name constraints.
func (ca *CA) Sign(host string, now time.Time) (*tls.Certificate, error) {
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, err
	}
	sn, err := serial()
	if err != nil {
		return nil, err
	}
	notAfter := now.Add(leafValidity)
	if notAfter.After(ca.Cert.NotAfter) {
		notAfter = ca.Cert.NotAfter
	}
	tmpl := &x509.Certificate{
		SerialNumber: sn,
		Subject:      pkix.Name{CommonName: host},
		NotBefore:    now.Add(-time.Hour),
		NotAfter:     notAfter,
		KeyUsage:     x509.KeyUsageDigitalSignature,
		ExtKeyUsage:  []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
		DNSNames:     []string{host},
	}
	if ca.CRLURL != "" {
		tmpl.CRLDistributionPoints = []string{ca.CRLURL}
	}
	der, err := x509.CreateCertificate(rand.Reader, tmpl, ca.Cert, key.Public(), ca.key)
	if err != nil {
		return nil, err
	}
	leaf, err := x509.ParseCertificate(der)
	if err != nil {
		return nil, err
	}
	return &tls.Certificate{Certificate: [][]byte{der, ca.Cert.Raw}, PrivateKey: key, Leaf: leaf}, nil
}

// CRL returns an empty certificate revocation list signed by the CA: no
// leaf is ever revoked (they live for one run), but a client that checks
// revocation gets a definite answer.
func (ca *CA) CRL(now time.Time) ([]byte, error) {
	return x509.CreateRevocationList(rand.Reader, &x509.RevocationList{
		Number:     big.NewInt(now.Unix()),
		ThisUpdate: now.Add(-time.Hour),
		NextUpdate: now.Add(leafValidity),
	}, ca.Cert, ca.key)
}
