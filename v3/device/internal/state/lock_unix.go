//go:build unix

package state

import (
	"errors"
	"os"

	"golang.org/x/sys/unix"
)

// openLock opens (or creates) the lock file without following a link.
func openLock(path string) (*os.File, error) {
	return os.OpenFile(path, os.O_RDWR|os.O_CREATE|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0o600)
}

// lockFile waits for an exclusive lock on f; it is held by the open file,
// so another process (or another open of the file) waits for it.
func lockFile(f *os.File) error {
	for {
		err := unix.Flock(int(f.Fd()), unix.LOCK_EX)
		if !errors.Is(err, unix.EINTR) {
			return err
		}
	}
}

func unlockFile(f *os.File) error {
	return unix.Flock(int(f.Fd()), unix.LOCK_UN)
}
