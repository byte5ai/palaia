//go:build windows

package state

import (
	"crypto/rand"
	"encoding/hex"
	"fmt"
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

// secureDir gives dir the user-only DACL. Files already inside inherit it
// (unless they carry a protected DACL of their own, as secret files do).
// palaia refuses a folder whose DACL it cannot set.
func secureDir(dir string) error {
	sd, err := userOnly(true)
	if err != nil {
		return err
	}
	dacl, _, err := sd.DACL()
	if err != nil {
		return err
	}
	if err := windows.SetNamedSecurityInfo(dir, windows.SE_FILE_OBJECT,
		windows.DACL_SECURITY_INFORMATION|windows.PROTECTED_DACL_SECURITY_INFORMATION, nil, nil, dacl, nil); err != nil {
		return fmt.Errorf("cannot make %s readable only by you: %w", dir, err)
	}
	return nil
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
