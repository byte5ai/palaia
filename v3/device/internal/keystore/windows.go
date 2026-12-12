//go:build windows

package keystore

import (
	"errors"
	"fmt"
	"syscall"
	"unsafe"
)

// Windows Credential Manager through advapi32's Cred* functions.
type winCred struct{}

func init() { osKeychain = winCred{} }

var (
	advapi32      = syscall.NewLazyDLL("advapi32.dll")
	procCredWrite = advapi32.NewProc("CredWriteW")
	procCredRead  = advapi32.NewProc("CredReadW")
	procCredDel   = advapi32.NewProc("CredDeleteW")
	procCredFree  = advapi32.NewProc("CredFree")
)

const (
	credTypeGeneric        = 1
	credPersistLocal       = 2
	errorNotFound    int64 = 1168
)

type credential struct {
	Flags              uint32
	Type               uint32
	TargetName         *uint16
	Comment            *uint16
	LastWritten        syscall.Filetime
	CredentialBlobSize uint32
	CredentialBlob     *byte
	Persist            uint32
	AttributeCount     uint32
	Attributes         uintptr
	TargetAlias        *uint16
	UserName           *uint16
}

func target(account string) string { return service + ": " + account }

func (winCred) available() bool { return advapi32.Load() == nil }

func (winCred) describe() string { return "Windows Credential Manager" }

func (winCred) set(account, secret string) error {
	t, err := syscall.UTF16PtrFromString(target(account))
	if err != nil {
		return err
	}
	user, _ := syscall.UTF16PtrFromString("palaia")
	blob := []byte(secret)
	c := credential{
		Type:               credTypeGeneric,
		TargetName:         t,
		CredentialBlobSize: uint32(len(blob)),
		CredentialBlob:     &blob[0],
		Persist:            credPersistLocal,
		UserName:           user,
	}
	r, _, e := procCredWrite.Call(uintptr(unsafe.Pointer(&c)), 0)
	if r == 0 {
		return fmt.Errorf("CredWrite: %v", e)
	}
	return nil
}

func (winCred) get(account string) (string, error) {
	t, err := syscall.UTF16PtrFromString(target(account))
	if err != nil {
		return "", err
	}
	var p *credential
	r, _, e := procCredRead.Call(uintptr(unsafe.Pointer(t)), credTypeGeneric, 0, uintptr(unsafe.Pointer(&p)))
	if r == 0 {
		if errno, ok := e.(syscall.Errno); ok && int64(errno) == errorNotFound {
			return "", ErrNotFound
		}
		return "", fmt.Errorf("CredRead: %v", e)
	}
	defer procCredFree.Call(uintptr(unsafe.Pointer(p)))
	blob := unsafe.Slice(p.CredentialBlob, p.CredentialBlobSize)
	return string(blob), nil
}

func (winCred) del(account string) error {
	t, err := syscall.UTF16PtrFromString(target(account))
	if err != nil {
		return err
	}
	r, _, e := procCredDel.Call(uintptr(unsafe.Pointer(t)), credTypeGeneric, 0)
	if r == 0 {
		if errno, ok := e.(syscall.Errno); ok && int64(errno) == errorNotFound {
			return ErrNotFound
		}
		return errors.New("CredDelete: " + e.Error())
	}
	return nil
}
