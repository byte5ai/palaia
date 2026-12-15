//go:build windows

package state

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"unsafe"

	"golang.org/x/sys/windows"
)

// On Windows a file's mode bits do not decide who may read it: a new file
// inherits its folder's DACL. The config folder therefore gets a protected
// DACL that lets only the user in (and passes that on to what is created
// inside), and every one of palaia's own files gets or is created with such
// a DACL of its own, so a key is never readable by others, whatever the
// folder allowed. Nothing else in the folder is changed.

// userOnly is a protected DACL with one entry: full access for the user
// running palaia, inherited by files and folders inside when inherit is set.
func userOnly(inherit bool) (*windows.SECURITY_DESCRIPTOR, error) {
	user, err := windows.GetCurrentProcessToken().GetTokenUser()
	if err != nil {
		return nil, err
	}
	flags := ""
	if inherit {
		flags = "OICI"
	}
	return windows.SecurityDescriptorFromString(fmt.Sprintf("D:P(A;%s;FA;;;%s)", flags, user.User.Sid))
}

// folder is palaia's config folder, opened itself: a symbolic link or
// junction in its place is refused, never followed (#993). The handle does
// not share delete access, so the folder cannot be renamed or replaced
// while palaia works in it; palaia's own files are opened and removed by
// their names in it.
type folder struct {
	h    windows.Handle
	path string
	info windows.ByHandleFileInformation
}

// openFolder opens the folder at dir itself (FILE_FLAG_OPEN_REPARSE_POINT),
// changing nothing. A missing folder gives an error matching
// fs.ErrNotExist.
func openFolder(dir string) (*folder, error) {
	p, err := windows.UTF16PtrFromString(dir)
	if err != nil {
		return nil, err
	}
	h, err := windows.CreateFile(p,
		windows.READ_CONTROL|windows.WRITE_DAC|windows.FILE_READ_ATTRIBUTES,
		windows.FILE_SHARE_READ|windows.FILE_SHARE_WRITE, nil, windows.OPEN_EXISTING,
		windows.FILE_FLAG_OPEN_REPARSE_POINT|windows.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if err != nil {
		perr := &os.PathError{Op: "open", Path: dir, Err: err}
		if errors.Is(perr, fs.ErrNotExist) {
			return nil, perr
		}
		return nil, cannotRestrict(dir, perr)
	}
	var info windows.ByHandleFileInformation
	if err := windows.GetFileInformationByHandle(h, &info); err != nil {
		_ = windows.CloseHandle(h)
		return nil, cannotRestrict(dir, err)
	}
	switch {
	case info.FileAttributes&windows.FILE_ATTRIBUTE_REPARSE_POINT != 0:
		_ = windows.CloseHandle(h)
		return nil, notOwnFolder(dir, "a link")
	case info.FileAttributes&windows.FILE_ATTRIBUTE_DIRECTORY == 0:
		_ = windows.CloseHandle(h)
		return nil, notOwnFolder(dir, "not a folder")
	}
	return &folder{h: h, path: dir, info: info}, nil
}

func (d *folder) close() { _ = windows.CloseHandle(d.h) }

// restrict gives the folder itself the user-only DACL, inherited by what
// is created inside from now on. It is set on the folder's handle with
// SetKernelObjectSecurity, which, unlike SetNamedSecurityInfo and
// SetSecurityInfo, does not propagate the new ACEs to what is already
// inside: other entries in the folder (the palaia program when it was
// installed there, files the user keeps there) stay as they are; palaia's
// own files get their own DACL (openOwn). palaia refuses a folder whose
// DACL it cannot set. The old DACL goes onto undo (#979).
func (d *folder) restrict(undo *undoer) error {
	if err := keepDACL(d.h, d.path, d.info, undo); err != nil {
		return err
	}
	return setUserOnly(d.h, d.path, true)
}

func (d *folder) openOwn(name string, undo *undoer) (*os.File, error) {
	return openOwn(filepath.Join(d.path, name), undo)
}

func (d *folder) checkOwn(name string) error { return checkOwn(filepath.Join(d.path, name)) }

// remove removes the entry name from the folder: a link is removed itself,
// never what it points to. A missing entry is no error.
func (d *folder) remove(name string) error {
	err := os.Remove(filepath.Join(d.path, name))
	if err == nil || errors.Is(err, fs.ErrNotExist) {
		return nil
	}
	return err
}

// notOwnFolder explains why palaia refuses the folder at path.
func notOwnFolder(path, what string) error {
	return fmt.Errorf("%s is %s, not a folder palaia keeps its files in; palaia does not read "+
		"or change what it points to. Make it a plain folder (or point %s at one), then run "+
		"the command again", path, what, DirEnv)
}

// checkOwn checks, changing nothing and following no link, that path is a
// plain file with no other name. A missing file gives an error matching
// fs.ErrNotExist.
func checkOwn(path string) error {
	h, err := openHandle(path, windows.FILE_READ_ATTRIBUTES)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(h)
	var info windows.ByHandleFileInformation
	if err := windows.GetFileInformationByHandle(h, &info); err != nil {
		return err
	}
	return plainInfo(path, info)
}

func plainInfo(path string, info windows.ByHandleFileInformation) error {
	switch {
	case info.FileAttributes&windows.FILE_ATTRIBUTE_REPARSE_POINT != 0:
		return notOwnFile(path, "a link")
	case info.FileAttributes&windows.FILE_ATTRIBUTE_DIRECTORY != 0:
		return notOwnFile(path, "not a plain file")
	case info.NumberOfLinks > 1:
		return notOwnFile(path, "a file with another name elsewhere (a hard link)")
	}
	return nil
}

// keepDACL puts how to give the object behind h its current DACL back onto
// undo: read now, set again through a handle opened afresh (never following
// a link) that must still be the same object.
func keepDACL(h windows.Handle, path string, info windows.ByHandleFileInformation, undo *undoer) error {
	sd, err := windows.GetSecurityInfo(h, windows.SE_FILE_OBJECT, windows.DACL_SECURITY_INFORMATION)
	if err != nil {
		return cannotRestrict(path, err)
	}
	control, _, err := sd.Control()
	if err != nil {
		return cannotRestrict(path, err)
	}
	flags := windows.SECURITY_INFORMATION(windows.DACL_SECURITY_INFORMATION | windows.UNPROTECTED_DACL_SECURITY_INFORMATION)
	if control&windows.SE_DACL_PROTECTED != 0 {
		flags = windows.DACL_SECURITY_INFORMATION | windows.PROTECTED_DACL_SECURITY_INFORMATION
	}
	if control&windows.SE_DACL_AUTO_INHERITED != 0 {
		// SetKernelObjectSecurity keeps the "auto-inherited" mark only when
		// it is asked to; without it the DACL comes back with the same
		// entries but without the mark.
		if err := sd.SetControl(windows.SE_DACL_AUTO_INHERIT_REQ, windows.SE_DACL_AUTO_INHERIT_REQ); err != nil {
			return cannotRestrict(path, err)
		}
	}
	undo.add(func() {
		g, err := openHandle(path, windows.READ_CONTROL|windows.WRITE_DAC|windows.FILE_READ_ATTRIBUTES)
		if err != nil {
			return
		}
		defer windows.CloseHandle(g)
		var now windows.ByHandleFileInformation
		if windows.GetFileInformationByHandle(g, &now) != nil || now.VolumeSerialNumber != info.VolumeSerialNumber ||
			now.FileIndexHigh != info.FileIndexHigh || now.FileIndexLow != info.FileIndexLow {
			return
		}
		_ = windows.SetKernelObjectSecurity(g, flags, sd)
	})
	return nil
}

// openOwn opens one of palaia's own files for reading after giving it the
// protected user-only DACL, replacing whatever it allowed before. It never
// follows a link: the name is opened itself (FILE_FLAG_OPEN_REPARSE_POINT),
// and a symbolic link or junction, a file with a second name (a hard link,
// whose DACL is shared with that name) or a folder is refused before palaia
// changes or reads anything. The file is read through a second handle that
// must be the same file. A missing file gives an error matching
// fs.ErrNotExist.
func openOwn(path string, undo *undoer) (*os.File, error) {
	h, err := openHandle(path, windows.READ_CONTROL|windows.WRITE_DAC|windows.FILE_READ_ATTRIBUTES)
	if err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return nil, err
		}
		return nil, cannotRestrict(path, err)
	}
	defer windows.CloseHandle(h)
	var info windows.ByHandleFileInformation
	if err := windows.GetFileInformationByHandle(h, &info); err != nil {
		return nil, cannotRestrict(path, err)
	}
	if err := plainInfo(path, info); err != nil {
		return nil, err
	}
	if err := keepDACL(h, path, info, undo); err != nil {
		return nil, err
	}
	if err := setUserOnly(h, path, false); err != nil {
		return nil, err
	}
	r, err := openHandle(path, windows.GENERIC_READ)
	if err != nil {
		return nil, err
	}
	var again windows.ByHandleFileInformation
	if err := windows.GetFileInformationByHandle(r, &again); err != nil ||
		again.VolumeSerialNumber != info.VolumeSerialNumber ||
		again.FileIndexHigh != info.FileIndexHigh || again.FileIndexLow != info.FileIndexLow {
		_ = windows.CloseHandle(r)
		return nil, fmt.Errorf("%s changed while palaia restricted it; run the command again", path)
	}
	return os.NewFile(uintptr(r), path), nil
}

// openHandle opens path itself, never what a link at it points to, with
// the given access (a folder too). A missing path gives an error matching
// fs.ErrNotExist.
func openHandle(path string, access uint32) (windows.Handle, error) {
	p, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return 0, err
	}
	flags := uint32(windows.FILE_FLAG_OPEN_REPARSE_POINT | windows.FILE_FLAG_BACKUP_SEMANTICS)
	h, err := windows.CreateFile(p, access,
		windows.FILE_SHARE_READ|windows.FILE_SHARE_WRITE|windows.FILE_SHARE_DELETE, nil,
		windows.OPEN_EXISTING, flags, 0)
	if err != nil {
		return 0, &os.PathError{Op: "open", Path: path, Err: err}
	}
	return h, nil
}

// setUserOnly gives the object behind h the protected user-only DACL with
// SetKernelObjectSecurity: the object alone, never anything inside it.
func setUserOnly(h windows.Handle, path string, inherit bool) error {
	sd, err := userOnly(inherit)
	if err != nil {
		return err
	}
	if err := windows.SetKernelObjectSecurity(h,
		windows.DACL_SECURITY_INFORMATION|windows.PROTECTED_DACL_SECURITY_INFORMATION, sd); err != nil {
		return cannotRestrict(path, err)
	}
	return nil
}

// mkdirTempPrivate creates a new folder in the temporary folder with the
// user-only DACL (inherited by what is created inside) from the first
// moment it exists, so nobody else can open it or put a file into it.
func mkdirTempPrivate(prefix string) (string, error) {
	sd, err := userOnly(true)
	if err != nil {
		return "", err
	}
	sa := &windows.SecurityAttributes{SecurityDescriptor: sd}
	sa.Length = uint32(unsafe.Sizeof(*sa))
	for range 100 {
		rnd := make([]byte, 8)
		if _, err := rand.Read(rnd); err != nil {
			return "", err
		}
		name := filepath.Join(os.TempDir(), prefix+hex.EncodeToString(rnd))
		p, err := windows.UTF16PtrFromString(name)
		if err != nil {
			return "", err
		}
		err = windows.CreateDirectory(p, sa)
		if err == nil {
			return name, nil
		}
		if !errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
			return "", &os.PathError{Op: "mkdir", Path: name, Err: err}
		}
	}
	return "", errors.New("cannot create a private temporary folder")
}

// createPrivate creates a new temporary file in dir that only the user may
// open, from the first moment it exists.
func createPrivate(dir string) (*os.File, error) {
	sd, err := userOnly(false)
	if err != nil {
		return nil, err
	}
	sa := &windows.SecurityAttributes{SecurityDescriptor: sd}
	sa.Length = uint32(unsafe.Sizeof(*sa))
	rnd := make([]byte, 8)
	if _, err := rand.Read(rnd); err != nil {
		return nil, err
	}
	name := filepath.Join(dir, ".tmp-"+hex.EncodeToString(rnd))
	p, err := windows.UTF16PtrFromString(name)
	if err != nil {
		return nil, err
	}
	h, err := windows.CreateFile(p, windows.GENERIC_READ|windows.GENERIC_WRITE, 0, sa,
		windows.CREATE_NEW, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		return nil, &os.PathError{Op: "create", Path: name, Err: err}
	}
	return os.NewFile(uintptr(h), name), nil
}
