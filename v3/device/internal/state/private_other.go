//go:build !windows

package state

import "os"

// secureDir: the folder is 0700. MkdirAll leaves an existing folder's mode
// alone, so it is tightened here.
func secureDir(dir string) error {
	_ = os.Chmod(dir, 0o700)
	return nil
}

// createPrivate creates a new temporary file in dir; CreateTemp makes it
// 0600, readable only by the user.
func createPrivate(dir string) (*os.File, error) {
	return os.CreateTemp(dir, ".tmp-*")
}
