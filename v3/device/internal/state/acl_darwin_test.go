//go:build darwin

package state_test

import (
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/keystore"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// On macOS an ACL entry lets others in whatever the mode bits say:
// chmod 0600 leaves "everyone allow read" in place. These tests set real
// ACLs with /bin/chmod +a and read them back with /bin/ls -le.

var aclEntry = regexp.MustCompile(`(?m)^\s*\d+: `)

func hasACL(t *testing.T, path string) bool {
	t.Helper()
	out, err := exec.Command("/bin/ls", "-lde", path).CombinedOutput()
	if err != nil {
		t.Fatalf("ls -le %s: %v: %s", path, err, out)
	}
	return aclEntry.Match(out)
}

func addACL(t *testing.T, path, entry string) {
	t.Helper()
	if out, err := exec.Command("/bin/chmod", "+a", entry, path).CombinedOutput(); err != nil {
		t.Fatalf("chmod +a %q %s: %v: %s", entry, path, err, out)
	}
	if !hasACL(t, path) {
		t.Fatalf("%s: the ACL did not take", path)
	}
}

const (
	everyoneReadsFolder = "everyone allow list,search,file_inherit,directory_inherit"
	everyoneReadsFile   = "everyone allow read"
)

// existingFolderWithACLs is existingFolder whose folder and files also
// carry an ACL that lets everyone read them, plus a file of the user's own
// with such an ACL.
func existingFolderWithACLs(t *testing.T) (dir, notes string) {
	t.Helper()
	dir = existingFolder(t)
	addACL(t, dir, everyoneReadsFolder)
	for _, name := range palaiaFiles {
		addACL(t, filepath.Join(dir, name), everyoneReadsFile)
	}
	notes = filepath.Join(dir, "notes.txt")
	if err := os.WriteFile(notes, []byte("mine"), 0o644); err != nil {
		t.Fatal(err)
	}
	addACL(t, notes, everyoneReadsFile)
	return dir, notes
}

// Every path that reads a file from the folder removes the ACL from the
// folder and from palaia's own files before the first read; the user's own
// file keeps its ACL.
func TestACLsOnPalaiasFolderAndFilesAreRemovedBeforeTheyAreRead(t *testing.T) {
	steps := map[string]func() error{
		"state.Load":         func() error { _, err := state.Load(); return err },
		"keystore.Load":      func() error { _, err := keystore.Load(hub, keystore.KindFile); return err },
		"devca.LoadOrCreate": func() error { _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); return err },
	}
	for name, step := range steps {
		t.Run(name, func(t *testing.T) {
			dir, notes := existingFolderWithACLs(t)
			if err := step(); err != nil {
				t.Fatal(err)
			}
			for _, p := range append([]string{dir}, filesIn(dir)...) {
				if hasACL(t, p) {
					t.Errorf("%s still has an ACL", p)
				}
			}
			if !hasACL(t, notes) {
				t.Errorf("%s is not palaia's, but its ACL was removed", notes)
			}
		})
	}
}

func filesIn(dir string) []string {
	var out []string
	for _, name := range palaiaFiles {
		out = append(out, filepath.Join(dir, name))
	}
	return out
}

// A file palaia writes into a folder whose ACL passes "everyone may read"
// on to new files (as one made by hand or a sync tool may) and the run's
// folder in a temporary folder that does so carry no ACL.
func TestNewFilesAndTheRunFolderInheritNoACL(t *testing.T) {
	parent := t.TempDir()
	addACL(t, parent, everyoneReadsFolder)
	probe := filepath.Join(parent, "probe")
	if err := os.WriteFile(probe, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(probe+"-dir", 0o700); err != nil {
		t.Fatal(err)
	}
	if !hasACL(t, probe) || !hasACL(t, probe+"-dir") {
		t.Fatal("new entries did not inherit the folder's ACL; the test proves nothing")
	}

	secret := filepath.Join(parent, "secret")
	if err := state.WriteFileAtomic(secret, []byte("key"), 0o600); err != nil {
		t.Fatal(err)
	}
	if hasACL(t, secret) {
		t.Errorf("%s inherited an ACL", secret)
	}

	t.Setenv("TMPDIR", parent)
	run, err := state.MkdirTemp("palaia-run-")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.HasPrefix(run, parent) {
		t.Fatalf("%s is not in %s", run, parent)
	}
	if hasACL(t, run) {
		t.Errorf("the run folder %s inherited an ACL", run)
	}
}
