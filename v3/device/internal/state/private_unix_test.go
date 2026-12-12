//go:build !windows

package state_test

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/keystore"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

const hub = "https://hub.example"

// existingFolder leaves a signed-in device folder whose folder and files
// others may read (0755, 0644), as an earlier version or a copy by hand may
// have left them.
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
	if err := os.Chmod(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"device-key", "ca-key.pem", "ca.pem", "ca.json", "device.json"} {
		if err := os.Chmod(filepath.Join(dir, name), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	return dir
}

func onlyTheUser(t *testing.T, path string, want os.FileMode) {
	t.Helper()
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != want {
		t.Errorf("%s is %o, want %o", path, info.Mode().Perm(), want)
	}
}

// B16 on Unix: every path that reads a file from the folder restricts it
// (0600) and the folder (0700) before the first read, even when nothing else
// ran before it (`palaia status` only reads).
func TestExistingFilesOthersMayReadAreRestrictedBeforeTheyAreRead(t *testing.T) {
	t.Run("the sign-in record (state.Load)", func(t *testing.T) {
		dir := existingFolder(t)
		if d, err := state.Load(); err != nil || d.ID != "dev_1" {
			t.Fatalf("%+v %v", d, err)
		}
		onlyTheUser(t, filepath.Join(dir, "device.json"), 0o600)
		onlyTheUser(t, dir, 0o700)
	})
	t.Run("the fallback device key (keystore.Load)", func(t *testing.T) {
		dir := existingFolder(t)
		if key, err := keystore.Load(hub, keystore.KindFile); err != nil || key != "pld_canary" {
			t.Fatalf("%q %v", key, err)
		}
		onlyTheUser(t, filepath.Join(dir, "device-key"), 0o600)
		onlyTheUser(t, dir, 0o700)
	})
	t.Run("the device CA (devca.LoadOrCreate)", func(t *testing.T) {
		dir := existingFolder(t)
		if _, created, err := devca.LoadOrCreate([]string{"api.example.com"}); err != nil || created {
			t.Fatalf("created=%v %v: the existing CA was not read", created, err)
		}
		for _, name := range []string{"ca-key.pem", "ca.pem", "ca.json"} {
			onlyTheUser(t, filepath.Join(dir, name), 0o600)
		}
	})
	t.Run("everything in the folder, whoever reads first", func(t *testing.T) {
		dir := existingFolder(t)
		if _, err := state.Load(); err != nil {
			t.Fatal(err)
		}
		for _, name := range []string{"device-key", "ca-key.pem", "ca.pem", "ca.json", "device.json"} {
			onlyTheUser(t, filepath.Join(dir, name), 0o600)
		}
	})
}

// The run's folder is 0700 (on Windows: runfiles_windows_test.go).
func TestTheRunFolderIsReadableOnlyByTheUser(t *testing.T) {
	t.Setenv("TMPDIR", t.TempDir())
	dir, err := state.MkdirTemp("palaia-run-")
	if err != nil {
		t.Fatal(err)
	}
	onlyTheUser(t, dir, 0o700)
}
