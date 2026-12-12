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
// inside), and every secret file is created with such a DACL of its own,
// so a key is never readable by others, whatever the folder allowed.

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

// secureDir gives dir the user-only DACL. Files already inside that inherit
// their DACL get it too; a file with ACEs of its own keeps them, so Dir and
// ReadFile also restrict every file (secureFile). palaia refuses a folder
// whose DACL it cannot set.
func secureDir(dir string) error {
	return setUserOnly(dir, true)
}

// secureFile gives an existing file the protected user-only DACL before
// palaia reads it, replacing whatever the file allowed before. A missing
// file gives an error matching fs.ErrNotExist.
func secureFile(path string) error {
	return setUserOnly(path, false)
}

func setUserOnly(path string, inherit bool) error {
	sd, err := userOnly(inherit)
	if err != nil {
		return err
	}
	dacl, _, err := sd.DACL()
	if err != nil {
		return err
	}
	if err := windows.SetNamedSecurityInfo(path, windows.SE_FILE_OBJECT,
		windows.DACL_SECURITY_INFORMATION|windows.PROTECTED_DACL_SECURITY_INFORMATION, nil, nil, dacl, nil); err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return &os.PathError{Op: "secure", Path: path, Err: err}
		}
		return fmt.Errorf("cannot make %s readable only by you: %w", path, err)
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
