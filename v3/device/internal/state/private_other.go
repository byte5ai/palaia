//go:build !windows

package state

import (
	"fmt"
	"os"
)

// secureDir makes the folder 0700. MkdirAll leaves an existing folder's
// mode alone, so it is tightened here; palaia refuses a folder it cannot
// tighten.
func secureDir(dir string) error {
	if err := os.Chmod(dir, 0o700); err != nil {
		return fmt.Errorf("cannot make %s readable only by you: %w", dir, err)
	}
	return nil
}

// secureFile makes an existing file 0600 before palaia reads it. A missing
// file gives an error matching fs.ErrNotExist.
func secureFile(path string) error {
	if err := os.Chmod(path, 0o600); err != nil {
		if os.IsNotExist(err) {
			return err
		}
		return fmt.Errorf("cannot make %s readable only by you: %w", path, err)
	}
	return nil
}

// createPrivate creates a new temporary file in dir; CreateTemp makes it
// 0600, readable only by the user.
func createPrivate(dir string) (*os.File, error) {
	return os.CreateTemp(dir, ".tmp-*")
}

// mkdirTempPrivate: MkdirTemp creates the folder 0700.
func mkdirTempPrivate(prefix string) (string, error) {
	return os.MkdirTemp("", prefix+"*")
}
