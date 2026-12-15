//go:build !windows

package state

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"syscall"

	"golang.org/x/sys/unix"
)

// clearACL removes an extended ACL from an open file or folder (macOS,
// acl_darwin.go; a no-op elsewhere). On macOS an ACL entry such as
// "everyone allow read" lets others in whatever the mode bits say, so chmod
// alone does not make a file private there. A variable, so tests can make
// the step fail.
var clearACL = clearExtendedACL

// folder is palaia's config folder, opened itself: never what a link at its
// path points to (#993). Its mode and ACL are changed through this handle,
// and palaia's own files are opened and removed relative to it, so a link
// or another folder put at the path meanwhile is never touched.
type folder struct {
	f    *os.File
	path string
}

// openFolder opens the folder at dir without following a link there. A
// link, or anything but a folder, is refused; a missing folder gives an
// error matching fs.ErrNotExist.
func openFolder(dir string) (*folder, error) {
	fd, err := unix.Open(dir, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC|unix.O_NONBLOCK, 0)
	if err != nil {
		if errors.Is(err, unix.ENOENT) {
			return nil, &os.PathError{Op: "open", Path: dir, Err: err}
		}
		if info, lerr := os.Lstat(dir); lerr == nil {
			if info.Mode()&fs.ModeSymlink != 0 {
				return nil, notOwnFolder(dir, "a link")
			}
			if !info.IsDir() {
				return nil, notOwnFolder(dir, "not a folder")
			}
		}
		return nil, cannotRestrict(dir, err)
	}
	return &folder{f: os.NewFile(uintptr(fd), dir), path: dir}, nil
}

func (d *folder) close() { _ = d.f.Close() }

// restrict makes the folder 0700 without an extended ACL, through its
// handle. MkdirAll leaves an existing folder's mode alone, so it is
// tightened here; palaia refuses a folder it cannot tighten. Only the
// folder changes: what is inside keeps its mode, so a program installed
// into the folder still runs. The old mode goes onto undo (#979), put back
// through the same handle.
func (d *folder) restrict(undo *undoer) error {
	info, err := d.f.Stat()
	if err != nil {
		return cannotRestrict(d.path, err)
	}
	if err := d.f.Chmod(0o700); err != nil {
		return cannotRestrict(d.path, err)
	}
	old := info.Mode().Perm()
	undo.add(func() { _ = d.f.Chmod(old) })
	if err := clearACL(d.f); err != nil {
		return cannotRestrict(d.path, err)
	}
	return nil
}

// openOwn opens one of palaia's own files in the folder for reading after
// making it readable only by the user (0600, no extended ACL). It never
// follows a link: a symbolic link, a file with a second name (a hard link,
// which chmod would change under its other name too) or anything but a
// plain file is refused before palaia changes or reads anything. Mode and
// ACL are changed through the opened file, so a file swapped in meanwhile
// is not touched. A missing file gives an error matching fs.ErrNotExist.
// What it changes goes onto undo (#979).
func (d *folder) openOwn(name string, undo *undoer) (*os.File, error) {
	path := filepath.Join(d.path, name)
	dirfd := int(d.f.Fd())
	open := func() (int, error) {
		return unix.Openat(dirfd, name, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK|unix.O_CLOEXEC, 0)
	}
	fd, err := open()
	if errors.Is(err, unix.EACCES) || errors.Is(err, unix.EPERM) {
		// The user owns the file but may not read it (an odd mode such as
		// 0200): restrict it by its name in the folder palaia holds open,
		// after checking that the name is the file itself, then open it
		// again.
		var st unix.Stat_t
		if err := unix.Fstatat(dirfd, name, &st, unix.AT_SYMLINK_NOFOLLOW); err != nil {
			return nil, &os.PathError{Op: "stat", Path: path, Err: err}
		}
		if err := d.plainFile(name); err != nil {
			return nil, err
		}
		if err := unix.Fchmodat(dirfd, name, 0o600, 0); err != nil {
			return nil, cannotRestrict(path, err)
		}
		old := uint32(st.Mode & 0o777)
		undo.add(func() { _ = unix.Fchmodat(dirfd, name, old, 0) })
		fd, err = open()
	}
	if err != nil {
		if errors.Is(err, unix.ENOENT) {
			return nil, &os.PathError{Op: "open", Path: path, Err: err}
		}
		if perr := d.plainFile(name); perr != nil {
			return nil, perr
		}
		return nil, cannotRestrict(path, err)
	}
	f := os.NewFile(uintptr(fd), path)
	reopen := func() (*os.File, error) {
		fd, err := open()
		if err != nil {
			return nil, err
		}
		return os.NewFile(uintptr(fd), path), nil
	}
	if err := restrictOpen(path, f, reopen, undo); err != nil {
		_ = f.Close()
		return nil, err
	}
	return f, nil
}

// checkOwn checks, changing nothing and following no link, that name in
// the folder is a plain file with no other name. A missing file gives an
// error matching fs.ErrNotExist.
func (d *folder) checkOwn(name string) error { return d.plainFile(name) }

// remove removes the entry name from the folder: a link is removed itself,
// never what it points to. A missing entry is no error.
func (d *folder) remove(name string) error {
	err := unix.Unlinkat(int(d.f.Fd()), name, 0)
	if err == nil || errors.Is(err, unix.ENOENT) {
		return nil
	}
	return &os.PathError{Op: "remove", Path: filepath.Join(d.path, name), Err: err}
}

// plainFile checks, without following a link, that name in the folder is a
// plain file with no other name.
func (d *folder) plainFile(name string) error {
	path := filepath.Join(d.path, name)
	var st unix.Stat_t
	if err := unix.Fstatat(int(d.f.Fd()), name, &st, unix.AT_SYMLINK_NOFOLLOW); err != nil {
		return &os.PathError{Op: "stat", Path: path, Err: err}
	}
	switch st.Mode & unix.S_IFMT {
	case unix.S_IFLNK:
		return notOwnFile(path, "a link")
	case unix.S_IFREG:
	default:
		return notOwnFile(path, "not a plain file")
	}
	if uint64(st.Nlink) > 1 {
		return notOwnFile(path, "a file with another name elsewhere (a hard link)")
	}
	return nil
}

func restrictOpen(path string, f *os.File, reopen func() (*os.File, error), undo *undoer) error {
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
	// Undone through a handle opened again in the folder without following
	// a link, once this one is closed, and only on the same file.
	old := info.Mode().Perm()
	undo.add(func() {
		if g, err := reopen(); err == nil {
			if now, err := g.Stat(); err == nil && os.SameFile(info, now) {
				_ = g.Chmod(old)
			}
			_ = g.Close()
		}
	})
	if err := clearACL(f); err != nil {
		return cannotRestrict(path, err)
	}
	return nil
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
// (macOS) is removed through the file before anything is written to it.
func createPrivate(dir string) (*os.File, error) {
	f, err := os.CreateTemp(dir, ".tmp-*")
	if err != nil {
		return nil, err
	}
	if err := clearACL(f); err != nil {
		_ = f.Close()
		_ = os.Remove(f.Name())
		return nil, cannotRestrict(f.Name(), err)
	}
	return f, nil
}

// mkdirTempPrivate: MkdirTemp creates the folder 0700; an ACL it inherited
// from the temporary folder (macOS) is removed through the folder's handle
// before it is used.
func mkdirTempPrivate(prefix string) (string, error) {
	dir, err := os.MkdirTemp("", prefix+"*")
	if err != nil {
		return "", err
	}
	d, err := openFolder(dir)
	if err == nil {
		err = clearACL(d.f)
		d.close()
	}
	if err != nil {
		_ = os.Remove(dir)
		return "", cannotRestrict(dir, err)
	}
	return dir, nil
}

// notOwnFolder explains why palaia refuses the folder at path.
func notOwnFolder(path, what string) error {
	return fmt.Errorf("%s is %s, not a folder palaia keeps its files in; palaia does not read "+
		"or change what it points to. Make it a plain folder (or point %s at one), then run "+
		"the command again", path, what, DirEnv)
}
