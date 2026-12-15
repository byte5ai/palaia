//go:build windows

package state_test

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/dacltest"
	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/keystore"
	"github.com/byte5ai/palaia/v3/device/internal/state"
	"golang.org/x/sys/windows"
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

// dacl is path's DACL as SDDL, to tell whether palaia changed it.
func dacl(t *testing.T, path string) string {
	t.Helper()
	sd, err := windows.GetNamedSecurityInfo(path, windows.SE_FILE_OBJECT, windows.DACL_SECURITY_INFORMATION)
	if err != nil {
		t.Fatal(err)
	}
	return sd.String()
}

// Every path through the folder restricts only the folder and palaia's own
// files. A file of the user's own with an ACE of its own, one that only
// inherits the folder's DACL (as the palaia program does when it was
// installed into the folder) and a folder inside keep their DACLs: the
// folder's new DACL is not pushed down to what is already inside.
func TestEntriesThatAreNotPalaiasStayAsTheyAre(t *testing.T) {
	steps := map[string]func() error{
		"state.Load (palaia status)": func() error { _, err := state.Load(); return err },
		"keystore.Load":              func() error { _, err := keystore.Load(hub, keystore.KindFile); return err },
		"devca.LoadOrCreate":         func() error { _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); return err },
		"state.Save":                 func() error { return state.Save(&state.Device{Hub: hub, ID: "dev_2"}) },
	}
	for name, step := range steps {
		t.Run(name, func(t *testing.T) {
			dir := existingFolder(t)
			own := filepath.Join(dir, "notes.txt")
			inherits := filepath.Join(dir, "palaia.exe")
			sub := filepath.Join(dir, "bin")
			for _, p := range []string{own, inherits} {
				if err := os.WriteFile(p, []byte("mine"), 0o644); err != nil {
					t.Fatal(err)
				}
			}
			if err := os.Mkdir(sub, 0o755); err != nil {
				t.Fatal(err)
			}
			dacltest.EveryoneReads(t, own)
			want := map[string]string{}
			for _, p := range []string{own, inherits, sub} {
				want[p] = dacl(t, p)
			}
			if err := step(); err != nil {
				t.Fatal(err)
			}
			for p, before := range want {
				if got := dacl(t, p); got != before {
					t.Errorf("%s is not palaia's, but its DACL changed:\n  %s\n  %s", p, before, got)
				}
			}
			dacltest.OnlyTheUser(t, dir)
		})
	}
}

// A hard or symbolic link under one of palaia's names is refused before
// palaia changes or reads anything: the file it points to keeps its DACL.
func TestALinkUnderOneOfPalaiasNamesIsRefused(t *testing.T) {
	links := map[string]func(target, name string) error{"symbolic link": os.Symlink, "hard link": os.Link}
	for kind, link := range links {
		t.Run(kind, func(t *testing.T) {
			dir := existingFolder(t)
			path := filepath.Join(dir, "device-key")
			target := filepath.Join(t.TempDir(), "device-key")
			if err := os.Rename(path, target); err != nil {
				t.Fatal(err)
			}
			dacltest.EveryoneReads(t, target)
			before := dacl(t, target)
			if err := link(target, path); err != nil {
				if errors.Is(err, windows.ERROR_PRIVILEGE_NOT_HELD) {
					t.Skip("creating a symbolic link needs a privilege this account lacks")
				}
				t.Fatal(err)
			}
			key, err := keystore.Load(hub, keystore.KindFile)
			if err == nil || key != "" || !strings.Contains(err.Error(), "link") {
				t.Errorf("keystore.Load went on with a %s as the key file: %q %v", kind, key, err)
			}
			if _, err := state.Load(); err == nil || !strings.Contains(err.Error(), "link") {
				t.Errorf("state.Load went on with a %s in the folder: %v", kind, err)
			}
			if got := dacl(t, target); got != before {
				t.Errorf("the link's target changed:\n  %s\n  %s", before, got)
			}
		})
	}
}

// Issue #979 on Windows: something that is not palaia's file under its last
// name leaves every DACL as it was (palaia checks every name first), and a
// DACL palaia cannot set on the last file puts back the DACLs it already
// set on the folder and the files before it.
func TestTheFolderIsRestrictedAllOrNothing(t *testing.T) {
	last := "ca.json"
	others := []string{".", "device.json", "device-key", "ca-key.pem", "ca.pem"}
	snapshot := func(t *testing.T, dir string) map[string]string {
		out := map[string]string{}
		for _, name := range others {
			out[name] = dacl(t, filepath.Join(dir, name))
		}
		return out
	}
	for kind, spoil := range map[string]func(t *testing.T, path string){
		"a link under the last name": func(t *testing.T, path string) {
			if err := os.Remove(path); err != nil {
				t.Fatal(err)
			}
			if err := os.Symlink(filepath.Join(t.TempDir(), "elsewhere"), path); err != nil {
				t.Fatal(err)
			}
		},
		"a last file whose DACL cannot be set": func(t *testing.T, path string) {
			dacltest.OwnerCannotChangeDACL(t, path)
		},
	} {
		t.Run(kind, func(t *testing.T) {
			dir := existingFolder(t)
			spoil(t, filepath.Join(dir, last))
			before := snapshot(t, dir)
			if _, err := state.Dir(false); err == nil {
				t.Fatal("Dir accepted the folder")
			}
			after := snapshot(t, dir)
			for _, name := range others {
				if after[name] != before[name] {
					t.Errorf("%s: DACL %s became %s", name, before[name], after[name])
				}
			}
		})
	}
}
