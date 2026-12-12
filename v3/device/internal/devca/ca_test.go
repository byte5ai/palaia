package devca

import (
	"crypto/x509"
	"os"
	"path/filepath"
	"runtime"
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
	roots.AddCert(ca.Cert)
	_, err = leaf.Leaf.Verify(x509.VerifyOptions{DNSName: host, Roots: roots})
	return err
}

func TestNameConstraintsPermitExactlyTheBoundHosts(t *testing.T) {
	t.Setenv(state.DirEnv, t.TempDir())
	ca, created, err := LoadOrCreate([]string{"API.Higgsfield.ai.", "api.example.com"})
	if err != nil || !created {
		t.Fatalf("created=%v err=%v", created, err)
	}
	if !ca.Cert.PermittedDNSDomainsCritical || len(ca.Cert.PermittedDNSDomains) != 2 {
		t.Fatalf("constraints: %v", ca.Cert.PermittedDNSDomains)
	}
	if len(ca.Cert.ExcludedIPRanges) != 2 {
		t.Fatalf("IP ranges not excluded: %v", ca.Cert.ExcludedIPRanges)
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
	if !ca.Cert.MaxPathLenZero || !ca.Cert.IsCA {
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
	if err != nil || created || a.Fingerprint() != b.Fingerprint() {
		t.Fatalf("same hosts gave a new CA: created=%v err=%v", created, err)
	}
	c, created, err := LoadOrCreate([]string{"a.example"})
	if err != nil || !created || c.Fingerprint() == a.Fingerprint() {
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
	if err != nil || !created || b.Fingerprint() == a.Fingerprint() {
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
	if err != nil || !created || ca.Fingerprint() == old.Fingerprint() {
		t.Fatalf("an expiring CA was kept: created=%v err=%v", created, err)
	}
}
