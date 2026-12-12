//go:build !windows

package state

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// failACL makes the ACL step (clearACL) fail for paths whose base name
// starts with prefix, as a volume or file whose ACL cannot be changed does.
func failACL(t *testing.T, prefix string) {
	t.Helper()
	orig := clearACL
	t.Cleanup(func() { clearACL = orig })
	clearACL = func(path string, follow bool) error {
		if strings.HasPrefix(filepath.Base(path), prefix) {
			return errors.New("injected: ACL cannot be removed")
		}
		return orig(path, follow)
	}
}

func folderWithRecord(t *testing.T) string {
	t.Helper()
	dir := filepath.Join(t.TempDir(), "palaia")
	t.Setenv(DirEnv, dir)
	if err := Save(&Device{Hub: "https://hub.example", ID: "dev_1"}); err != nil {
		t.Fatal(err)
	}
	return dir
}

// The steps that restrict palaia's folder and files (folder: mode, ACL;
// file: open without following links, check, mode, ACL, same file, read)
// stop the whole operation when one fails: nothing is read, nothing is
// half-written, and no temporary file or folder is left behind.
func TestAFailedRestrictStepStopsTheOperation(t *testing.T) {
	t.Run("the folder's ACL", func(t *testing.T) {
		folderWithRecord(t)
		failACL(t, "palaia")
		if _, err := Load(); err == nil {
			t.Fatal("Load read the record from a folder it could not restrict")
		}
	})
	t.Run("a file's ACL before it is read", func(t *testing.T) {
		folderWithRecord(t)
		failACL(t, "device.json")
		raw, err := ReadFile("device.json")
		if err == nil || raw != nil {
			t.Fatalf("read %q from a file it could not restrict (%v)", raw, err)
		}
	})
	t.Run("the new file's ACL before it is written", func(t *testing.T) {
		dir := folderWithRecord(t)
		before, err := os.ReadFile(filepath.Join(dir, "device.json"))
		if err != nil {
			t.Fatal(err)
		}
		failACL(t, ".tmp-")
		if err := Save(&Device{Hub: "https://other.example", ID: "dev_2"}); err == nil {
			t.Fatal("Save wrote through a file it could not restrict")
		}
		after, err := os.ReadFile(filepath.Join(dir, "device.json"))
		if err != nil || string(after) != string(before) {
			t.Fatalf("the record changed: %q -> %q (%v)", before, after, err)
		}
		leftovers(t, dir, ".tmp-")
	})
	t.Run("the run folder's ACL", func(t *testing.T) {
		tmp := t.TempDir()
		t.Setenv("TMPDIR", tmp)
		failACL(t, "palaia-run-")
		if dir, err := MkdirTemp("palaia-run-"); err == nil {
			t.Fatalf("MkdirTemp gave %s, which it could not restrict", dir)
		}
		leftovers(t, tmp, "palaia-run-")
	})
}

func leftovers(t *testing.T, dir, prefix string) {
	t.Helper()
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	for _, e := range entries {
		if strings.HasPrefix(e.Name(), prefix) {
			t.Errorf("left %s behind", e.Name())
		}
	}
}
