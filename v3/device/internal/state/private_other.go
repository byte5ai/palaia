//go:build !windows

package state

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"syscall"
)

// clearACL removes an extended ACL from path (macOS, acl_darwin.go; a no-op
// elsewhere). On macOS an ACL entry such as "everyone allow read" lets
// others in whatever the mode bits say, so chmod alone does not make a file
// private there. follow says whether a link at path is followed. A
// variable, so tests can make the step fail.
var clearACL = clearExtendedACL

// checkDir checks, changing nothing, that dir is a folder.
func checkDir(dir string) error {
	info, err := os.Stat(dir)
	if err != nil {
		return err
	}
	if !info.IsDir() {
		return fmt.Errorf("%s is not a folder", dir)
	}
	return nil
}

// checkOwn checks, changing nothing and following no link, that path is a
// plain file with no other name. A missing file gives an error matching
// fs.ErrNotExist.
func checkOwn(path string) error { return plainFile(path) }

// secureDir makes the folder 0700 without an extended ACL. MkdirAll leaves
// an existing folder's mode alone, so it is tightened here; palaia refuses
// a folder it cannot tighten. Only the folder changes: what is inside keeps
// its mode, so a program installed into the folder still runs. The old
// mode goes onto undo.
func secureDir(dir string, undo *undoer) error {
	info, err := os.Stat(dir)
	if err != nil {
		return err
	}
	if !info.IsDir() {
		return fmt.Errorf("%s is not a folder", dir)
	}
	old := info.Mode().Perm()
	if err := os.Chmod(dir, 0o700); err != nil {
		return cannotRestrict(dir, err)
	}
	undo.add(func() { _ = os.Chmod(dir, old) })
	if err := clearACL(dir, true); err != nil {
		return cannotRestrict(dir, err)
	}
	return nil
}

// openOwn opens one of palaia's own files for reading after making it
// readable only by the user (0600, no extended ACL). It never follows a
// link: a symbolic link, a file with a second name (a hard link, which
// chmod would change under its other name too) or anything but a plain
// file is refused before palaia changes or reads anything. Mode and ACL are
// changed through the opened file, or by a path checked to name it, so a
// file swapped in meanwhile is not touched. A missing file gives an error
// matching fs.ErrNotExist.
func openOwn(path string, undo *undoer) (*os.File, error) {
	f, err := openNoFollow(path)
	if errors.Is(err, fs.ErrPermission) {
		// The user owns the file but may not read it (an odd mode such as
		// 0200): restrict it by its name, after checking that the name is
		// the file itself, then open it again.
		info, perr := os.Lstat(path)
		if perr != nil {
			return nil, perr
		}
		if err := checkPlain(path, info); err != nil {
			return nil, err
		}
		if err := os.Chmod(path, 0o600); err != nil {
			return nil, cannotRestrict(path, err)
		}
		old := info.Mode().Perm()
		undo.add(func() { _ = os.Chmod(path, old) })
		f, err = openNoFollow(path)
	}
	if err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return nil, err
		}
		if perr := plainFile(path); perr != nil {
			return nil, perr
		}
		return nil, cannotRestrict(path, err)
	}
	if err := restrictOpen(path, f, undo); err != nil {
		_ = f.Close()
		return nil, err
	}
	return f, nil
}

func restrictOpen(path string, f *os.File, undo *undoer) error {
	info, err := f.Stat()
	if err != nil {
		return err
	}
	if err := checkPlain(path, info); err != nil {
		return err
	}
	if err := f.Chmod(0o600); err != nil {
		return cannotRestrict(path, err)
	}
	// Undone through the same file, or, once it is closed, by a handle
	// opened again without following a link.
	old := info.Mode().Perm()
	undo.add(func() {
		if g, err := openNoFollow(path); err == nil {
			if now, err := g.Stat(); err == nil && os.SameFile(info, now) {
				_ = g.Chmod(old)
			}
			_ = g.Close()
		}
	})
	if err := clearACL(path, false); err != nil {
		return cannotRestrict(path, err)
	}
	// clearACL works on the name: it must still name the file opened.
	now, err := os.Lstat(path)
	if err != nil || !os.SameFile(info, now) {
		return fmt.Errorf("%s changed while palaia restricted it; run the command again", path)
	}
	return nil
}

// openNoFollow opens path for reading; a symbolic link at path is an error
// (O_NOFOLLOW), and a FIFO does not block the open (O_NONBLOCK; it is
// refused afterwards).
func openNoFollow(path string) (*os.File, error) {
	return os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
}

// plainFile checks, without following a link, that path is a plain file
// with no other name.
func plainFile(path string) error {
	info, err := os.Lstat(path)
	if err != nil {
		return err
	}
	return checkPlain(path, info)
}

func checkPlain(path string, info fs.FileInfo) error {
	switch {
	case info.Mode()&fs.ModeSymlink != 0:
		return notOwnFile(path, "a link")
	case !info.Mode().IsRegular():
		return notOwnFile(path, "not a plain file")
	}
	if st, ok := info.Sys().(*syscall.Stat_t); ok && uint64(st.Nlink) > 1 {
		return notOwnFile(path, "a file with another name elsewhere (a hard link)")
	}
	return nil
}

// createPrivate creates a new temporary file in dir; CreateTemp makes it
// 0600, readable only by the user, and an ACL it inherited from its folder
// (macOS) is removed before anything is written to it.
func createPrivate(dir string) (*os.File, error) {
	f, err := os.CreateTemp(dir, ".tmp-*")
	if err != nil {
		return nil, err
	}
	if err := clearACL(f.Name(), false); err != nil {
		_ = f.Close()
		_ = os.Remove(f.Name())
		return nil, cannotRestrict(f.Name(), err)
	}
	return f, nil
}

// mkdirTempPrivate: MkdirTemp creates the folder 0700; an ACL it inherited
// from the temporary folder (macOS) is removed before it is used.
func mkdirTempPrivate(prefix string) (string, error) {
	dir, err := os.MkdirTemp("", prefix+"*")
	if err != nil {
		return "", err
	}
	if err := clearACL(dir, false); err != nil {
		_ = os.Remove(dir)
		return "", cannotRestrict(dir, err)
	}
	return dir, nil
}
