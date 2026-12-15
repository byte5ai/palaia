package keystore

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"os"
	"runtime"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

func TestFileStoreRoundTripAndMode(t *testing.T) {
	t.Setenv(state.DirEnv, t.TempDir())
	t.Setenv(Env, KindFile)
	where, err := Store("https://hub.example", "pld_abc")
	if err != nil || where != KindFile {
		t.Fatalf("%s %v", where, err)
	}
	got, err := Load("https://hub.example", KindFile)
	if err != nil || got != "pld_abc" {
		t.Fatalf("%q %v", got, err)
	}
	p, _ := FilePath()
	if info, err := os.Stat(p); err != nil || (runtime.GOOS != "windows" && info.Mode().Perm() != 0o600) {
		t.Fatalf("%v %v", info, err)
	}
	if err := Delete("https://hub.example"); err != nil {
		t.Fatal(err)
	}
	if _, err := Load("https://hub.example", KindFile); !errors.Is(err, ErrNotFound) {
		t.Fatalf("after delete: %v", err)
	}
}

func TestForcingAKeychainThatIsNotThereFails(t *testing.T) {
	t.Setenv(state.DirEnv, t.TempDir())
	t.Setenv(Env, KindKeychain)
	saved := osKeychain
	osKeychain = nil
	defer func() { osKeychain = saved }()
	if _, err := Store("h", "pld_x"); err == nil {
		t.Fatal("stored without a keychain although the keychain was required")
	}
	p, _ := FilePath()
	if _, err := os.Stat(p); !os.IsNotExist(err) {
		t.Fatal("fell back to the file although the keychain was required")
	}
}

type brokenKeychain struct{}

func (brokenKeychain) set(string, string) error   { return errors.New("locked") }
func (brokenKeychain) get(string) (string, error) { return "", errors.New("locked") }
func (brokenKeychain) del(string) error           { return nil }
func (brokenKeychain) available() bool            { return true }
func (brokenKeychain) describe() string           { return "broken" }

func TestAKeychainThatRefusesFallsBackToTheFile(t *testing.T) {
	t.Setenv(state.DirEnv, t.TempDir())
	t.Setenv(Env, "")
	saved := osKeychain
	osKeychain = brokenKeychain{}
	defer func() { osKeychain = saved }()
	where, err := Store("h", "pld_y")
	if err != nil || where != KindFile {
		t.Fatalf("%s %v", where, err)
	}
	if got, _ := Load("h", where); got != "pld_y" {
		t.Fatalf("%q", got)
	}
}

// TestOSKeychain writes, reads and deletes a throwaway entry in the real
// OS keychain. CI sets PALAIA_TEST_OS_KEYCHAIN=1 on macOS and Windows.
func TestOSKeychain(t *testing.T) {
	if os.Getenv("PALAIA_TEST_OS_KEYCHAIN") != "1" {
		t.Skip("set PALAIA_TEST_OS_KEYCHAIN=1 to use the real keychain")
	}
	if osKeychain == nil || !osKeychain.available() {
		t.Fatal("no usable keychain on this machine")
	}
	b := make([]byte, 8)
	_, _ = rand.Read(b)
	account := "palaia-test-" + hex.EncodeToString(b)
	secret := `pld_with "quotes" and \ backslash`
	if err := osKeychain.set(account, secret); err != nil {
		t.Fatal(err)
	}
	defer func() { _ = osKeychain.del(account) }()
	got, err := osKeychain.get(account)
	if err != nil || got != secret {
		t.Fatalf("%q %v", got, err)
	}
	if err := osKeychain.set(account, "pld_second"); err != nil {
		t.Fatal(err)
	}
	if got, _ := osKeychain.get(account); got != "pld_second" {
		t.Fatalf("update: %q", got)
	}
	if err := osKeychain.del(account); err != nil {
		t.Fatal(err)
	}
	if _, err := osKeychain.get(account); !errors.Is(err, ErrNotFound) {
		t.Fatalf("after delete: %v", err)
	}
}

// unusable is a keychain that is there but cannot be used now (locked, its
// service not running).
type unusable struct{}

func (unusable) set(string, string) error   { return errors.New("unusable") }
func (unusable) get(string) (string, error) { return "", errors.New("unusable") }
func (unusable) del(string) error           { return errors.New("unusable") }
func (unusable) available() bool            { return false }
func (unusable) describe() string           { return "the test keychain" }

// Issue #934: a key kept in a keychain that cannot be used now is not
// reported as removed; Delete alone skipped such a keychain silently.
func TestDeleteFromRefusesAKeychainThatCannotBeUsed(t *testing.T) {
	t.Setenv("PALAIA_DEVICE_DIR", t.TempDir())
	old := osKeychain
	osKeychain = unusable{}
	t.Cleanup(func() { osKeychain = old })
	if err := DeleteFrom("https://hub.example", KindKeychain); err == nil {
		t.Error("a key in an unusable keychain was reported as removed")
	}
	if err := DeleteFrom("https://hub.example", KindFile); err != nil {
		t.Errorf("file: %v", err)
	}
}
