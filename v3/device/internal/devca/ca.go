// Package devca is the device's own certificate authority. It signs the
// certificates the local helper shows for hosts that have a credential. The
// CA carries X.509 name constraints that permit exactly those host names
// (each one, but no name below it) and no IP address, so even a stolen CA
// key cannot vouch for any other site. It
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

// CA is the loaded device CA: one or more authorities, each a self-signed
// certificate with its own key. Hosts that overlap (one is the other or a
// subdomain of it) never share an authority: an authority excludes the
// subdomains of each of its hosts, which would also exclude the other.
type CA struct {
	// CertPEM holds every authority's certificate, PEM, in order.
	CertPEM []byte
	Hosts   []string
	// CRLBase, when set (http://127.0.0.1:port), makes every leaf name
	// CRLBase + CRLPath(i) as its CRL distribution point, i being the
	// authority that signed it. The helper serves an empty CRL there (see
	// CRL), because Windows' Schannel, as curl drives it with a CA file,
	// insists on knowing the revocation status of each certificate in the
	// chain.
	CRLBase string

	auths  []*authority
	mu     sync.Mutex
	leaves map[string]*tls.Certificate
}

type authority struct {
	cert  *x509.Certificate
	key   crypto.Signer
	hosts []string
}

// meta is ca.json: the host group of each authority, in the order of the
// certificates in ca.pem and the keys in ca-key.pem.
type meta struct {
	Authorities [][]string `json:"authorities"`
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

// overlap: a is b, or one is a subdomain of the other.
func overlap(a, b string) bool {
	return a == b || strings.HasSuffix(a, "."+b) || strings.HasSuffix(b, "."+a)
}

// groups splits normalized hosts into groups without overlapping names, one
// per authority; the same hosts always give the same groups. No hosts give
// one empty group: an authority that vouches for nothing.
func groups(hosts []string) [][]string {
	out := [][]string{}
	for _, h := range hosts {
		placed := false
		for i := range out {
			if !slices.ContainsFunc(out[i], func(o string) bool { return overlap(o, h) }) {
				out[i] = append(out[i], h)
				placed = true
				break
			}
		}
		if !placed {
			out = append(out, []string{h})
		}
	}
	if len(out) == 0 {
		out = append(out, nil)
	}
	return out
}

// excluded is what an authority for these hosts excludes: every subdomain
// of each (the leading period means "subdomains only", as Go's crypto/x509,
// OpenSSL, LibreSSL and NSS/webpki read a DNS name constraint), or, without
// any host, every name.
func excluded(hosts []string) []string {
	if len(hosts) == 0 {
		// An empty PermittedDNSDomains would mean "no DNS constraint".
		return []string{""}
	}
	out := make([]string, len(hosts))
	for i, h := range hosts {
		out[i] = "." + h
	}
	return out
}

// LoadOrCreate returns the CA for exactly these hosts from the config
// folder, creating a new one when there is none, its host set or name
// constraints differ, it is unreadable, or it nears its end. The key file
// is readable only by the user (state.WriteFileAtomic).
func LoadOrCreate(hosts []string) (*CA, bool, error) {
	hosts = NormalizeHosts(hosts)
	dir, err := state.Dir(true)
	if err != nil {
		return nil, false, err
	}
	// Recovery, creation and publication under one lock across processes
	// (issue #1046): otherwise a second device program started at the same
	// moment discards this one's ".next" files as a cut-off save, or
	// publishes a mix of two generations.
	unlock, err := state.Lock(state.CALock)
	if err != nil {
		return nil, false, err
	}
	defer unlock()
	if err := finishSave(dir); err != nil {
		return nil, false, err
	}
	if ca, err := load(); err == nil && slices.Equal(ca.Hosts, hosts) && !ca.nearEnd(time.Now()) {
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

func (ca *CA) nearEnd(now time.Time) bool {
	for _, a := range ca.auths {
		if a.cert.NotAfter.Sub(now) <= renewBefore {
			return true
		}
	}
	return false
}

// load reads the CA through state.ReadFile, which makes each file readable
// only by the user before reading it and refuses one it cannot restrict.
func load() (*CA, error) {
	return loadWith(state.ReadFile)
}

// loadWith reads the three files through read, by their published names.
func loadWith(read func(name string) ([]byte, error)) (*CA, error) {
	certPEM, err := read("ca.pem")
	if err != nil {
		return nil, err
	}
	keyPEM, err := read("ca-key.pem")
	if err != nil {
		return nil, err
	}
	rawMeta, err := read("ca.json")
	if err != nil {
		return nil, err
	}
	var m meta
	if err := json.Unmarshal(rawMeta, &m); err != nil {
		return nil, err
	}
	certs, err := pemBlocks(certPEM, "CERTIFICATE")
	if err != nil {
		return nil, err
	}
	keys, err := pemBlocks(keyPEM, "PRIVATE KEY")
	if err != nil {
		return nil, err
	}
	if len(m.Authorities) == 0 || len(certs) != len(m.Authorities) || len(keys) != len(certs) {
		return nil, errors.New("CA files do not match")
	}
	var all []string
	for _, g := range m.Authorities {
		all = append(all, g...)
	}
	hosts := NormalizeHosts(all)
	// The stored groups must be the ones these hosts give, and each
	// certificate must constrain exactly its group: a CA from before
	// subdomains were excluded, or a tampered ca.json, is replaced.
	want := groups(hosts)
	if len(want) != len(m.Authorities) {
		return nil, errors.New("CA host groups do not match")
	}
	ca := &CA{Hosts: hosts, leaves: map[string]*tls.Certificate{}}
	for i := range certs {
		if !slices.Equal(NormalizeHosts(m.Authorities[i]), want[i]) {
			return nil, errors.New("CA host groups do not match")
		}
		cert, err := x509.ParseCertificate(certs[i])
		if err != nil {
			return nil, err
		}
		key, err := x509.ParsePKCS8PrivateKey(keys[i])
		if err != nil {
			return nil, err
		}
		signer, ok := key.(crypto.Signer)
		if !ok || !publicKeyMatches(cert, signer) {
			return nil, errors.New("CA key does not match its certificate")
		}
		if !cert.IsCA || !cert.PermittedDNSDomainsCritical ||
			!slices.Equal(cert.PermittedDNSDomains, want[i]) ||
			!slices.Equal(cert.ExcludedDNSDomains, excluded(want[i])) {
			return nil, errors.New("CA name constraints do not match its host list")
		}
		ca.auths = append(ca.auths, &authority{cert: cert, key: signer, hosts: want[i]})
		ca.CertPEM = append(ca.CertPEM, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: certs[i]})...)
	}
	return ca, nil
}

func pemBlocks(raw []byte, typ string) ([][]byte, error) {
	var out [][]byte
	for {
		var b *pem.Block
		b, raw = pem.Decode(raw)
		if b == nil {
			break
		}
		if b.Type != typ {
			return nil, fmt.Errorf("unexpected PEM block %q", b.Type)
		}
		out = append(out, b.Bytes)
	}
	if len(out) == 0 {
		return nil, fmt.Errorf("no %s", typ)
	}
	return out, nil
}

func publicKeyMatches(cert *x509.Certificate, key crypto.Signer) bool {
	pub, ok := key.Public().(interface{ Equal(crypto.PublicKey) bool })
	return ok && pub.Equal(cert.PublicKey)
}

func serial() (*big.Int, error) {
	return rand.Int(rand.Reader, new(big.Int).Lsh(big.NewInt(1), 127))
}

func create(hosts []string, now time.Time) (*CA, error) {
	ca := &CA{Hosts: hosts, leaves: map[string]*tls.Certificate{}}
	name, _ := os.Hostname()
	for i, g := range groups(hosts) {
		cn := "palaia device CA " + name
		if i > 0 {
			// A name of its own, so no client mixes up the issuers.
			cn += fmt.Sprintf(" (%d)", i+1)
		}
		a, err := newAuthority(g, cn, now)
		if err != nil {
			return nil, err
		}
		ca.auths = append(ca.auths, a)
		ca.CertPEM = append(ca.CertPEM, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: a.cert.Raw})...)
	}
	return ca, nil
}

func newAuthority(hosts []string, cn string, now time.Time) (*authority, error) {
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, err
	}
	sn, err := serial()
	if err != nil {
		return nil, err
	}
	tmpl := &x509.Certificate{
		SerialNumber: sn,
		Subject: pkix.Name{
			Organization: []string{"palaia"},
			CommonName:   cn,
		},
		NotBefore:             now.Add(-time.Hour),
		NotAfter:              now.Add(caValidity),
		KeyUsage:              x509.KeyUsageCertSign | x509.KeyUsageCRLSign,
		BasicConstraintsValid: true,
		IsCA:                  true,
		MaxPathLen:            0,
		MaxPathLenZero:        true,
		// Exactly the bound hosts: each permitted, every name below it
		// excluded, and no IP address at all.
		PermittedDNSDomainsCritical: true,
		PermittedDNSDomains:         hosts,
		ExcludedDNSDomains:          excluded(hosts),
		ExcludedIPRanges: []*net.IPNet{
			{IP: net.IPv4zero.To4(), Mask: net.CIDRMask(0, 32)},
			{IP: net.IPv6zero, Mask: net.CIDRMask(0, 128)},
		},
	}
	der, err := x509.CreateCertificate(rand.Reader, tmpl, tmpl, key.Public(), key)
	if err != nil {
		return nil, err
	}
	cert, err := x509.ParseCertificate(der)
	if err != nil {
		return nil, err
	}
	return &authority{cert: cert, key: key, hosts: hosts}, nil
}

func (ca *CA) save(dir string) error {
	var keyPEM []byte
	m := meta{}
	for _, a := range ca.auths {
		der, err := x509.MarshalPKCS8PrivateKey(a.key)
		if err != nil {
			return err
		}
		keyPEM = append(keyPEM, pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: der})...)
		m.Authorities = append(m.Authorities, append([]string{}, a.hosts...))
	}
	rawMeta, err := json.Marshal(m)
	if err != nil {
		return err
	}
	// The certificates and their host list decide what the device trusts,
	// so they are kept like the key: only the user may change them.
	//
	// The key, the certificates and the host list belong together, so the
	// three change as one (SPEC-707): each is written aside under its
	// ".next" name first, ca.json last, and only then published in the same
	// order. ca.json's rename is the commit: until then the CA the system
	// trusts stays whole on disk (finishSave).
	data := map[string][]byte{"ca-key.pem": keyPEM, "ca.pem": ca.CertPEM, "ca.json": rawMeta}
	for _, name := range caFiles {
		if err := state.WriteFileAtomic(filepath.Join(dir, name+nextSuffix), data[name], 0o600); err != nil {
			return err
		}
	}
	return publishNext(dir)
}

// caFiles are the device CA's files, in the order they are saved and
// published; ca.json, last, is the commit.
var caFiles = []string{"ca-key.pem", "ca.pem", "ca.json"}

const nextSuffix = ".next"

// publishNext renames every ".next" file that is still there over its
// published name, in caFiles order, and syncs the folder.
func publishNext(dir string) error {
	for _, name := range caFiles {
		next := filepath.Join(dir, name+nextSuffix)
		if _, err := os.Lstat(next); errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err := state.Rename(next, filepath.Join(dir, name)); err != nil {
			return err
		}
	}
	return state.SyncDir(dir)
}

// finishSave completes or discards a CA save a process end (a crash, a
// power cut) or an error cut off. With ca.json.next there, every file was
// written aside: the save is published to its end if the set it leaves
// (".next" where there is one, the published file otherwise) is a whole CA.
// Without it the save never got that far: what was written aside goes, and
// the published CA, untouched, stays the one the system trusts.
func finishSave(dir string) error {
	next := func(name string) string { return filepath.Join(dir, name+nextSuffix) }
	if !slices.ContainsFunc(caFiles, func(name string) bool {
		_, err := os.Lstat(next(name))
		return err == nil
	}) {
		return nil
	}
	if _, err := os.Lstat(next("ca.json")); err == nil {
		read := func(name string) ([]byte, error) {
			if _, err := os.Lstat(next(name)); err == nil {
				return state.ReadFile(name + nextSuffix)
			}
			return state.ReadFile(name)
		}
		if _, err := loadWith(read); err == nil {
			return publishNext(dir)
		}
	}
	for _, name := range caFiles {
		if err := state.Remove(next(name)); err != nil {
			return err
		}
	}
	return state.SyncDir(dir)
}

// Certs are the authorities' certificates.
func (ca *CA) Certs() []*x509.Certificate {
	out := make([]*x509.Certificate, len(ca.auths))
	for i, a := range ca.auths {
		out[i] = a.cert
	}
	return out
}

// Fingerprints are the SHA-256 of each authority's certificate, for
// `palaia status`.
func (ca *CA) Fingerprints() []string {
	out := make([]string, len(ca.auths))
	for i, a := range ca.auths {
		sum := sha256.Sum256(a.cert.Raw)
		out[i] = fmt.Sprintf("%X", sum[:])
	}
	return out
}

// Covers reports whether host is one of the CA's hosts.
func (ca *CA) Covers(host string) bool {
	hs := NormalizeHosts([]string{host})
	return len(hs) == 1 && slices.Contains(ca.Hosts, hs[0])
}

// Leaf returns (and caches) a server certificate for host, from the
// authority that holds it. It refuses hosts the CA does not cover: the
// clients would reject such a certificate anyway.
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

// signer is the authority holding host, else the first one.
func (ca *CA) signer(host string) int {
	for i, a := range ca.auths {
		if slices.Contains(a.hosts, host) {
			return i
		}
	}
	return 0
}

// Sign issues a leaf for any name, without the Covers check, from the
// authority holding the name (else the first one). The helper only calls it
// through Leaf; tests use it to forge a certificate for a host outside the
// name constraints.
func (ca *CA) Sign(host string, now time.Time) (*tls.Certificate, error) {
	i := ca.signer(host)
	a := ca.auths[i]
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, err
	}
	sn, err := serial()
	if err != nil {
		return nil, err
	}
	notAfter := now.Add(leafValidity)
	if notAfter.After(a.cert.NotAfter) {
		notAfter = a.cert.NotAfter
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
	if ca.CRLBase != "" {
		tmpl.CRLDistributionPoints = []string{ca.CRLBase + CRLPath(i)}
	}
	der, err := x509.CreateCertificate(rand.Reader, tmpl, a.cert, key.Public(), a.key)
	if err != nil {
		return nil, err
	}
	leaf, err := x509.ParseCertificate(der)
	if err != nil {
		return nil, err
	}
	return &tls.Certificate{Certificate: [][]byte{der, a.cert.Raw}, PrivateKey: key, Leaf: leaf}, nil
}

// CRLPath is where the helper serves authority i's revocation list.
func CRLPath(i int) string {
	if i == 0 {
		return "/palaia-ca.crl"
	}
	return fmt.Sprintf("/palaia-ca-%d.crl", i+1)
}

// CRL returns the empty certificate revocation list the authority whose
// CRLPath is path signs, or false for any other path: no leaf is ever
// revoked (they live for one run), but a client that checks revocation gets
// a definite answer.
func (ca *CA) CRL(path string, now time.Time) ([]byte, bool, error) {
	for i, a := range ca.auths {
		if path != CRLPath(i) {
			continue
		}
		der, err := x509.CreateRevocationList(rand.Reader, &x509.RevocationList{
			Number:     big.NewInt(now.Unix()),
			ThisUpdate: now.Add(-time.Hour),
			NextUpdate: now.Add(leafValidity),
		}, a.cert, a.key)
		return der, true, err
	}
	return nil, false, nil
}
