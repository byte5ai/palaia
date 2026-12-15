//go:build !windows

package state_test

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// modes are the folder's and palaia's own files' modes, by name ("." is the folder).
func modes(t *testing.T, dir string) map[string]os.FileMode {
	t.Helper()
	out := map[string]os.FileMode{}
	for _, name := range append([]string{"."}, palaiaFiles...) {
		info, err := os.Lstat(filepath.Join(dir, name))
		if err != nil {
			t.Fatal(err)
		}
		if name == "." || info.Mode().IsRegular() {
			out[name] = info.Mode().Perm()
		}
	}
	return out
}

// Issue #979: something that is not palaia's file under its last name (the
// fifth checked) leaves the folder and the four files before it exactly as
// they were: palaia checks every name before it changes anything.
func TestAnInvalidLaterFileChangesNothing(t *testing.T) {
	for kind, replace := range map[string]func(t *testing.T, path string){
		"a link": func(t *testing.T, path string) {
			if err := os.Symlink(filepath.Join(t.TempDir(), "elsewhere"), path); err != nil {
				t.Fatal(err)
			}
		},
		"a folder": func(t *testing.T, path string) {
			if err := os.Mkdir(path, 0o755); err != nil {
				t.Fatal(err)
			}
		},
		"a hard link": func(t *testing.T, path string) {
			other := filepath.Join(t.TempDir(), "other")
			if err := os.WriteFile(other, []byte("{}"), 0o644); err != nil {
				t.Fatal(err)
			}
			if err := os.Link(other, path); err != nil {
				t.Fatal(err)
			}
		},
	} {
		t.Run(kind, func(t *testing.T) {
			dir := existingFolder(t)
			if err := os.Chmod(dir, 0o750); err != nil {
				t.Fatal(err)
			}
			for _, name := range palaiaFiles {
				if err := os.Chmod(filepath.Join(dir, name), 0o640); err != nil {
					t.Fatal(err)
				}
			}
			last := filepath.Join(dir, palaiaFiles[len(palaiaFiles)-1])
			if err := os.Remove(last); err != nil {
				t.Fatal(err)
			}
			replace(t, last)
			before := modes(t, dir)
			if _, err := state.Dir(false); err == nil {
				t.Fatal("Dir accepted the folder")
			}
			after := modes(t, dir)
			for name, mode := range before {
				if after[name] != mode {
					t.Errorf("%s changed from %o to %o", name, mode, after[name])
				}
			}
		})
	}
}
