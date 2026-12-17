//go:build !windows

package state

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// #1091: when the CA lock cannot be opened, the sign-out stops before it
// removes anything and says why; a save running meanwhile could otherwise
// publish the removed CA again.
func TestClearWithoutTheCALockRemovesNothing(t *testing.T) {
	dir := folderWithRecord(t)
	if err := WriteFileAtomic(filepath.Join(dir, "ca.pem"), []byte("ca\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	// Something that cannot be opened as the lock file.
	if err := os.Mkdir(filepath.Join(dir, CALock), 0o700); err != nil {
		t.Fatal(err)
	}
	err := Clear()
	if err == nil || !strings.Contains(err.Error(), "lock") {
		t.Fatalf("Clear went on without the CA lock: %v", err)
	}
	for _, name := range []string{"device.json", "ca.pem"} {
		if _, err := os.Lstat(filepath.Join(dir, name)); err != nil {
			t.Errorf("Clear removed %s without the CA lock: %v", name, err)
		}
	}
}
