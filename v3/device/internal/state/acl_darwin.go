//go:build darwin

package state

import (
	"encoding/binary"
	"errors"
	"os"
	"runtime"
	"syscall"
	"unsafe"

	"golang.org/x/sys/unix"
)

// clearExtendedACL removes the extended ACL of the open file or folder f
// with fsetattrlist(2) and ATTR_CMN_EXTENDED_SECURITY, as `chmod -N` does,
// without cgo. The attribute is a kauth_filesec (xnu bsd/sys/kauth.h)
// behind an attrreference; an entry count of KAUTH_FILESEC_NOACL deletes
// the ACL (xnu bsd/vfs/vfs_attrlist.c, setattrlist_internal). A file
// without an ACL stays as it is. A volume without ACL support (ENOTSUP)
// has none to remove. Through the open file, never a name (#993): what is
// changed is the file palaia opened and checked, whatever its name names
// meanwhile.
func clearExtendedACL(f *os.File) error {
	const (
		filesecMagic = 0x012cc16d // KAUTH_FILESEC_MAGIC
		noACL        = 0xffffffff // KAUTH_FILESEC_NOACL
		// fsec_magic, fsec_owner and fsec_group (two 16-byte GUIDs), then
		// acl_entrycount and acl_flags: KAUTH_FILESEC_SIZE(0).
		filesecSize = 4 + 16 + 16 + 4 + 4
		refSize     = 8 // struct attrreference
	)
	buf := make([]byte, refSize+filesecSize)
	binary.LittleEndian.PutUint32(buf[0:], refSize)     // attr_dataoffset, from the reference itself
	binary.LittleEndian.PutUint32(buf[4:], filesecSize) // attr_length
	binary.LittleEndian.PutUint32(buf[refSize:], filesecMagic)
	binary.LittleEndian.PutUint32(buf[refSize+36:], noACL) // acl_entrycount
	attrs := unix.Attrlist{Bitmapcount: unix.ATTR_BIT_MAP_COUNT, Commonattr: unix.ATTR_CMN_EXTENDED_SECURITY}
	conn, err := f.SyscallConn()
	if err != nil {
		return err
	}
	var errno syscall.Errno
	if err := conn.Control(func(fd uintptr) {
		_, _, errno = syscall.Syscall6(unix.SYS_FSETATTRLIST, fd,
			uintptr(unsafe.Pointer(&attrs)), uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)), 0, 0)
	}); err != nil {
		return err
	}
	runtime.KeepAlive(buf)
	runtime.KeepAlive(&attrs)
	if errno == 0 || errors.Is(errno, unix.ENOTSUP) || errors.Is(errno, unix.EOPNOTSUPP) {
		return nil
	}
	return errno
}
