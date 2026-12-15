//go:build !windows

package state_test

import (
	"errors"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/keystore"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

const hub = "https://hub.example"

// palaiaFiles are palaia's own files in the folder.
var palaiaFiles = []string{"device.json", "device-key", "ca-key.pem", "ca.pem", "ca.json"}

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

// others puts entries into the folder that are not palaia's: the palaia
// program itself, as install.sh leaves it when PALAIA_INSTALL_DIR is the
// config folder, a file and a folder the user keeps there, and links to a
// file and a folder elsewhere. It returns each path with the mode it must
// keep.
func others(t *testing.T, dir string) map[string]os.FileMode {
	t.Helper()
	outside := t.TempDir()
	want := map[string]os.FileMode{}
	add := func(path string, mode os.FileMode, make func() error) {
		if err := make(); err != nil {
			t.Fatal(err)
		}
		if err := os.Chmod(path, mode); err != nil {
			t.Fatal(err)
		}
		want[path] = mode
	}
	program := filepath.Join(dir, "palaia")
	add(program, 0o755, func() error { return os.WriteFile(program, []byte("#!/bin/sh\necho ran\n"), 0o755) })
	notes := filepath.Join(dir, "notes.txt")
	add(notes, 0o644, func() error { return os.WriteFile(notes, []byte("mine"), 0o644) })
	sub := filepath.Join(dir, "bin")
	add(sub, 0o755, func() error { return os.Mkdir(sub, 0o755) })
	file := filepath.Join(outside, "file.txt")
	add(file, 0o644, func() error { return os.WriteFile(file, []byte("elsewhere"), 0o644) })
	folder := filepath.Join(outside, "folder")
	add(folder, 0o755, func() error { return os.Mkdir(folder, 0o755) })
	for link, target := range map[string]string{"file-link": file, "folder-link": folder} {
		if err := os.Symlink(target, filepath.Join(dir, link)); err != nil {
			t.Fatal(err)
		}
	}
	return want
}

// The first `palaia status` made every entry in the folder 0600 (or 0700),
// following links: with PALAIA_INSTALL_DIR set to the config folder the
// program lost its execute bit and the next call failed (exit 126). Every
// path through the folder now restricts only the folder and palaia's own
// files and leaves everything else exactly as it was.
func TestEntriesThatAreNotPalaiasStayAsTheyAre(t *testing.T) {
	steps := map[string]func() error{
		"state.Load (palaia status)":   func() error { _, err := state.Load(); return err },
		"keystore.Load":                func() error { _, err := keystore.Load(hub, keystore.KindFile); return err },
		"devca.LoadOrCreate":           func() error { _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); return err },
		"state.Save":                   func() error { return state.Save(&state.Device{Hub: hub, ID: "dev_2"}) },
		"state.Dir(true)":              func() error { _, err := state.Dir(true); return err },
		"state.ReadFile":               func() error { _, err := state.ReadFile("ca.pem"); return err },
		"state.Clear (palaia signout)": func() error { return state.Clear() },
	}
	for name, step := range steps {
		t.Run(name, func(t *testing.T) {
			dir := existingFolder(t)
			want := others(t, dir)
			for range 2 {
				if err := step(); err != nil {
					t.Fatal(err)
				}
				for path, mode := range want {
					onlyTheUser(t, path, mode)
				}
				out, err := exec.Command(filepath.Join(dir, "palaia")).Output()
				if err != nil || string(out) != "ran\n" {
					t.Fatalf("the program in the folder no longer runs: %q %v", out, err)
				}
			}
		})
	}
}

// readers are the paths that read each of palaia's own files.
var readers = map[string]func() error{
	"device.json": func() error { _, err := state.Load(); return err },
	"device-key":  func() error { _, err := keystore.Load(hub, keystore.KindFile); return err },
	"ca-key.pem":  func() error { _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); return err },
	"ca.pem":      func() error { _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); return err },
	"ca.json":     func() error { _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); return err },
}

// replaceWith puts something else under one of palaia's names: the file
// moves elsewhere (0644, as another program keeps it) and link makes the
// name point to it.
func replaceWith(t *testing.T, dir, name string, link func(target, name string) error) (string, []byte) {
	t.Helper()
	path := filepath.Join(dir, name)
	content, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	target := filepath.Join(t.TempDir(), name)
	if err := os.WriteFile(target, content, 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := link(target, path); err != nil {
		t.Fatal(err)
	}
	return target, content
}

// A symbolic or hard link under one of palaia's names is refused before
// palaia changes or reads anything: what it points to keeps its mode and
// content, whichever command comes first. `palaia signout` removes the link
// itself, never its target.
func TestALinkUnderOneOfPalaiasNamesIsRefused(t *testing.T) {
	links := map[string]func(target, name string) error{"symbolic link": os.Symlink, "hard link": os.Link}
	for kind, link := range links {
		for _, name := range palaiaFiles {
			t.Run(kind+" as "+name, func(t *testing.T) {
				dir := existingFolder(t)
				target, content := replaceWith(t, dir, name, link)
				check := func(step string, err error) {
					t.Helper()
					if err == nil || !strings.Contains(err.Error(), "link") {
						t.Errorf("%s went on with a %s as %s: %v", step, kind, name, err)
					}
					onlyTheUser(t, target, 0o644)
					if got, _ := os.ReadFile(target); string(got) != string(content) {
						t.Errorf("%s changed the link's target", step)
					}
				}
				check("the reader", readers[name]())
				check("state.Load", func() error { _, err := state.Load(); return err }())
				_, err := state.Dir(false)
				check("state.Dir", err)
				if name != "device-key" {
					if err := state.Clear(); err != nil {
						t.Fatal(err)
					}
					if _, err := os.Lstat(filepath.Join(dir, name)); !errors.Is(err, fs.ErrNotExist) {
						t.Errorf("state.Clear left %s: %v", name, err)
					}
					onlyTheUser(t, target, 0o644)
				}
			})
		}
	}
}

// Something that is not a plain file under one of palaia's names is
// refused, and a FIFO does not make the command hang.
func TestSomethingElseUnderOneOfPalaiasNamesIsRefused(t *testing.T) {
	dir := existingFolder(t)
	path := filepath.Join(dir, "device.json")
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := syscall.Mkfifo(path, 0o644); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { _, err := state.Load(); done <- err }()
	select {
	case err := <-done:
		if err == nil || !strings.Contains(err.Error(), "not a plain file") {
			t.Fatalf("state.Load went on with a FIFO as device.json: %v", err)
		}
	case <-time.After(10 * time.Second):
		t.Fatal("state.Load hangs on a FIFO as device.json")
	}
}

// #993: the folder's path is a link to a folder that is not palaia's. A
// failing `palaia status` changed that folder from 0755 to 0700, and signout
// removed files in it. Nothing reads, restricts or removes through the link.
func TestALinkInPlaceOfTheFolderIsRefusedAndItsTargetKept(t *testing.T) {
	foreign := filepath.Join(t.TempDir(), "foreign")
	if err := os.Mkdir(foreign, 0o755); err != nil {
		t.Fatal(err)
	}
	record := filepath.Join(foreign, "device.json")
	if err := os.WriteFile(record, []byte(`{"hub":"https://hub.example"}`), 0o644); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(t.TempDir(), "palaia")
	if err := os.Symlink(foreign, link); err != nil {
		t.Fatal(err)
	}
	t.Setenv(state.DirEnv, link)
	steps := map[string]func() error{
		"state.Dir":      func() error { _, err := state.Dir(false); return err },
		"state.Load":     func() error { _, err := state.Load(); return err },
		"state.ReadFile": func() error { _, err := state.ReadFile("device.json"); return err },
		"state.Clear":    state.Clear,
		"state.Save":     func() error { return state.Save(&state.Device{Hub: hub}) },
	}
	for step, run := range steps {
		if err := run(); err == nil || !strings.Contains(err.Error(), "is a link") {
			t.Errorf("%s went on through a link in place of the folder: %v", step, err)
		}
		onlyTheUser(t, foreign, 0o755)
		onlyTheUser(t, record, 0o644)
	}
	if got, err := os.ReadFile(record); err != nil || !strings.Contains(string(got), "hub.example") {
		t.Errorf("the folder behind the link lost its file: %q %v", got, err)
	}
}
