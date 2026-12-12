//go:build windows

package state_test

import (
	"errors"
	"os"
	"path/filepath"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/dacltest"
	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/keystore"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

const hub = "https://hub.example"

// B16: on Windows a file inherits its folder's DACL; mode 0600 does not
// keep anyone out. With a device folder other users may read, the fallback
// device key and the CA's private key must still be readable only by the
// user: a protected DACL with one entry, for the user.
func TestSecretsAreReadableOnlyByTheUserInAFolderOthersMayRead(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "palaia")
	if err := os.Mkdir(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	// Everyone may read the folder and whatever is created in it.
	dacltest.EveryoneReads(t, dir)
	t.Setenv(state.DirEnv, dir)
	t.Setenv(keystore.Env, keystore.KindFile)

	if _, err := keystore.Store(hub, "pld_canary"); err != nil {
		t.Fatal(err)
	}
	if _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); err != nil {
		t.Fatal(err)
	}
	if err := state.Save(&state.Device{Hub: hub, ID: "dev_1", KeyStore: keystore.KindFile}); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"device-key", "ca-key.pem", "ca.pem", "ca.json", "device.json"} {
		dacltest.OnlyTheUser(t, filepath.Join(dir, name))
	}
	dacltest.OnlyTheUser(t, dir)
}

// existingFolder leaves a signed-in device folder whose files were written
// before palaia restricted them (or were copied in by hand): the folder and
// every file carry an explicit ACE that lets Everyone read them.
func existingFolder(t *testing.T) string {
	t.Helper()
	dir := filepath.Join(t.TempDir(), "palaia")
	t.Setenv(state.DirEnv, dir)
	t.Setenv(keystore.Env, keystore.KindFile)
	if _, err := keystore.Store(hub, "pld_canary"); err != nil {
		t.Fatal(err)
	}
	if _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); err != nil {
		t.Fatal(err)
	}
	if err := state.Save(&state.Device{Hub: hub, ID: "dev_1", KeyStore: keystore.KindFile}); err != nil {
		t.Fatal(err)
	}
	dacltest.EveryoneReads(t, dir)
	for _, name := range []string{"device-key", "ca-key.pem", "ca.pem", "ca.json", "device.json"} {
		dacltest.EveryoneReads(t, filepath.Join(dir, name))
	}
	return dir
}

// B16 for files that already exist: every path that reads a file from the
// folder restricts it and the folder to the user before the first read,
// even when nothing else ran before it (`palaia status` only reads).
func TestExistingFilesOthersMayReadAreRestrictedBeforeTheyAreRead(t *testing.T) {
	t.Run("the sign-in record (state.Load)", func(t *testing.T) {
		dir := existingFolder(t)
		if d, err := state.Load(); err != nil || d.ID != "dev_1" {
			t.Fatalf("%+v %v", d, err)
		}
		dacltest.OnlyTheUser(t, filepath.Join(dir, "device.json"))
		dacltest.OnlyTheUser(t, dir)
	})
	t.Run("the fallback device key (keystore.Load)", func(t *testing.T) {
		dir := existingFolder(t)
		if key, err := keystore.Load(hub, keystore.KindFile); err != nil || key != "pld_canary" {
			t.Fatalf("%q %v", key, err)
		}
		dacltest.OnlyTheUser(t, filepath.Join(dir, "device-key"))
		dacltest.OnlyTheUser(t, dir)
	})
	t.Run("the device CA (devca.LoadOrCreate)", func(t *testing.T) {
		dir := existingFolder(t)
		if _, created, err := devca.LoadOrCreate([]string{"api.example.com"}); err != nil || created {
			t.Fatalf("created=%v %v: the existing CA was not read", created, err)
		}
		for _, name := range []string{"ca-key.pem", "ca.pem", "ca.json"} {
			dacltest.OnlyTheUser(t, filepath.Join(dir, name))
		}
		dacltest.OnlyTheUser(t, dir)
	})
	t.Run("everything in the folder, whoever reads first", func(t *testing.T) {
		dir := existingFolder(t)
		if _, err := state.Load(); err != nil {
			t.Fatal(err)
		}
		for _, name := range []string{"device-key", "ca-key.pem", "ca.pem", "ca.json", "device.json"} {
			dacltest.OnlyTheUser(t, filepath.Join(dir, name))
		}
	})
}

// B16: a file palaia cannot restrict is not read; the command stops.
func TestAKeyFilePalaiaCannotRestrictIsNotRead(t *testing.T) {
	dir := existingFolder(t)
	dacltest.OwnerCannotChangeDACL(t, filepath.Join(dir, "device-key"))
	key, err := keystore.Load(hub, keystore.KindFile)
	if err == nil || key != "" {
		t.Fatalf("read the key %q from a file others may read (err %v)", key, err)
	}
	if errors.Is(err, keystore.ErrNotFound) {
		t.Fatalf("reported a missing key instead of the refusal: %v", err)
	}
	if _, err := state.Load(); err == nil {
		t.Fatal("state.Load went on in a folder with a file it cannot restrict")
	}
}

// B16: the folder for one run's files is readable only by the user, even
// when the system's temporary folder lets everyone read what is created in
// it.
func TestTheRunFolderIsReadableOnlyByTheUser(t *testing.T) {
	tmp := t.TempDir()
	dacltest.EveryoneReads(t, tmp)
	t.Setenv("TMP", tmp)
	t.Setenv("TEMP", tmp)
	dir, err := state.MkdirTemp("palaia-run-")
	if err != nil {
		t.Fatal(err)
	}
	if filepath.Dir(dir) != tmp {
		t.Fatalf("%s is not in %s", dir, tmp)
	}
	dacltest.OnlyTheUser(t, dir)
}
