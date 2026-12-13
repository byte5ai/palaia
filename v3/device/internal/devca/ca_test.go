package devca

import (
	"crypto/rand"
	"crypto/x509"
	"encoding/pem"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

func verify(t *testing.T, ca *CA, host string) error {
	t.Helper()
	leaf, err := ca.Sign(host, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	roots := x509.NewCertPool()
	for _, c := range ca.Certs() {
		roots.AddCert(c)
	}
	_, err = leaf.Leaf.Verify(x509.VerifyOptions{DNSName: host, Roots: roots})
	return err
}

func (ca *CA) fp() string { return strings.Join(ca.Fingerprints(), ",") }

func TestNameConstraintsPermitExactlyTheBoundHosts(t *testing.T) {
	t.Setenv(state.DirEnv, t.TempDir())
	ca, created, err := LoadOrCreate([]string{"API.Higgsfield.ai.", "api.example.com"})
	if err != nil || !created {
		t.Fatalf("created=%v err=%v", created, err)
	}
	if len(ca.Certs()) != 1 {
		t.Fatalf("%d authorities for two separate hosts", len(ca.Certs()))
	}
	cert := ca.Certs()[0]
	if !cert.PermittedDNSDomainsCritical || len(cert.PermittedDNSDomains) != 2 {
		t.Fatalf("constraints: %v", cert.PermittedDNSDomains)
	}
	if len(cert.ExcludedIPRanges) != 2 {
		t.Fatalf("IP ranges not excluded: %v", cert.ExcludedIPRanges)
	}
	if err := verify(t, ca, "api.higgsfield.ai"); err != nil {
		t.Fatalf("bound host rejected: %v", err)
	}
	for _, host := range []string{"evil.example.org", "higgsfield.ai", "api.higgsfield.ai.evil.org"} {
		if err := verify(t, ca, host); err == nil {
			t.Errorf("a leaf for %s verified", host)
		}
	}
	if _, err := ca.Leaf("evil.example.org"); err == nil {
		t.Error("Leaf issued a certificate for an unbound host")
	}
	if !cert.MaxPathLenZero || !cert.IsCA {
		t.Error("CA may sign sub-CAs")
	}
}

func TestNoHostsMeansNoNameVerifies(t *testing.T) {
	t.Setenv(state.DirEnv, t.TempDir())
	ca, _, err := LoadOrCreate(nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, host := range []string{"api.higgsfield.ai", "example.com"} {
		if err := verify(t, ca, host); err == nil {
			t.Errorf("a CA without hosts vouches for %s", host)
		}
	}
}

func TestRenewedOnlyWhenTheHostSetChanges(t *testing.T) {
	dir := t.TempDir()
	t.Setenv(state.DirEnv, dir)
	a, _, err := LoadOrCreate([]string{"a.example", "b.example"})
	if err != nil {
		t.Fatal(err)
	}
	b, created, err := LoadOrCreate([]string{"B.example", "a.example"})
	if err != nil || created || a.fp() != b.fp() {
		t.Fatalf("same hosts gave a new CA: created=%v err=%v", created, err)
	}
	c, created, err := LoadOrCreate([]string{"a.example"})
	if err != nil || !created || c.fp() == a.fp() {
		t.Fatalf("changed hosts kept the CA: created=%v err=%v", created, err)
	}
	if err := verify(t, c, "b.example"); err == nil {
		t.Error("the renewed CA still vouches for a removed host")
	}
	if runtime.GOOS != "windows" {
		info, err := os.Stat(filepath.Join(dir, "ca-key.pem"))
		if err != nil || info.Mode().Perm() != 0o600 {
			t.Fatalf("ca-key.pem: %v %v", info, err)
		}
	}
}

func TestATamperedHostListIsNotTrusted(t *testing.T) {
	dir := t.TempDir()
	t.Setenv(state.DirEnv, dir)
	a, _, err := LoadOrCreate([]string{"a.example"})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "ca.json"), []byte(`{"hosts":["evil.example"]}`), 0o644); err != nil {
		t.Fatal(err)
	}
	b, created, err := LoadOrCreate([]string{"evil.example"})
	if err != nil || !created || b.fp() == a.fp() {
		t.Fatalf("a host list that disagrees with the certificate was used: created=%v", created)
	}
}

func TestACANearItsEndIsReplaced(t *testing.T) {
	dir := t.TempDir()
	t.Setenv(state.DirEnv, dir)
	old, err := create([]string{"a.example"}, time.Now().Add(-caValidity+renewBefore/2))
	if err != nil {
		t.Fatal(err)
	}
	if err := old.save(dir); err != nil {
		t.Fatal(err)
	}
	ca, created, err := LoadOrCreate([]string{"a.example"})
	if err != nil || !created || ca.fp() == old.fp() {
		t.Fatalf("an expiring CA was kept: created=%v err=%v", created, err)
	}
}

// B15: a permitted DNS name also permits every name below it (RFC 5280
// §4.2.1.10), so the CA must exclude the subdomains of each bound host.
func TestASubdomainOfABoundHostIsNotVouchedFor(t *testing.T) {
	t.Setenv(state.DirEnv, t.TempDir())
	ca, _, err := LoadOrCreate([]string{"api.higgsfield.ai"})
	if err != nil {
		t.Fatal(err)
	}
	if err := verify(t, ca, "api.higgsfield.ai"); err != nil {
		t.Fatalf("bound host rejected: %v", err)
	}
	for _, host := range []string{"evil.api.higgsfield.ai", "a.b.api.higgsfield.ai"} {
		if err := verify(t, ca, host); err == nil {
			t.Errorf("a leaf for %s verified", host)
		}
	}
}

// B15: overlapping hosts cannot share an authority (excluding the
// subdomains of example.com would exclude api.example.com), so they get one
// each, and every one of them still verifies.
func TestOverlappingHostsGetSeparateAuthorities(t *testing.T) {
	t.Setenv(state.DirEnv, t.TempDir())
	hosts := []string{"example.com", "api.example.com", "v2.api.example.com", "other.org"}
	ca, _, err := LoadOrCreate(hosts)
	if err != nil {
		t.Fatal(err)
	}
	if n := len(ca.Certs()); n != 3 {
		t.Fatalf("%d authorities, want 3", n)
	}
	subjects := map[string]bool{}
	for _, c := range ca.Certs() {
		subjects[c.Subject.String()] = true
		for _, p := range c.PermittedDNSDomains {
			for _, q := range c.PermittedDNSDomains {
				if p != q && (strings.HasSuffix(p, "."+q) || strings.HasSuffix(q, "."+p)) {
					t.Errorf("%s and %s share an authority", p, q)
				}
			}
		}
	}
	if len(subjects) != 3 {
		t.Errorf("authorities share a name: %v", subjects)
	}
	pool := x509.NewCertPool()
	for _, c := range ca.Certs() {
		pool.AddCert(c)
	}
	for _, host := range hosts {
		leaf, err := ca.Leaf(host)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := leaf.Leaf.Verify(x509.VerifyOptions{DNSName: host, Roots: pool}); err != nil {
			t.Errorf("%s rejected: %v", host, err)
		}
	}
	for _, host := range []string{"evil.example.com", "evil.api.example.com", "x.v2.api.example.com", "evil.other.org"} {
		if err := verify(t, ca, host); err == nil {
			t.Errorf("a leaf for %s verified", host)
		}
	}
	// The same hosts load as the same CA.
	again, created, err := LoadOrCreate(hosts)
	if err != nil || created || again.fp() != ca.fp() {
		t.Fatalf("reloaded: created=%v err=%v", created, err)
	}
}

// A CA written before subdomains were excluded is replaced, not reused.
func TestACAWithoutTheSubdomainExclusionIsReplaced(t *testing.T) {
	dir := t.TempDir()
	t.Setenv(state.DirEnv, dir)
	ca, _, err := LoadOrCreate([]string{"api.higgsfield.ai"})
	if err != nil {
		t.Fatal(err)
	}
	a := ca.auths[0]
	// Re-sign the same group the way the first release did.
	tmpl := *a.cert
	tmpl.ExcludedDNSDomains = nil
	der, err := x509.CreateCertificate(rand.Reader, &tmpl, &tmpl, a.key.Public(), a.key)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "ca.pem"), pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}), 0o644); err != nil {
		t.Fatal(err)
	}
	b, created, err := LoadOrCreate([]string{"api.higgsfield.ai"})
	if err != nil || !created || b.fp() == ca.fp() {
		t.Fatalf("an old CA was kept: created=%v err=%v", created, err)
	}
	if err := verify(t, b, "evil.api.higgsfield.ai"); err == nil {
		t.Error("the replacement vouches for a subdomain")
	}
}
