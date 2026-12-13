//go:build darwin

package state

import (
	"encoding/binary"
	"errors"

	"golang.org/x/sys/unix"
)

// clearExtendedACL removes path's extended ACL with setattrlist(2) and
// ATTR_CMN_EXTENDED_SECURITY, as `chmod -N` does, without cgo. The
// attribute is a kauth_filesec (xnu bsd/sys/kauth.h) behind an
// attrreference; an entry count of KAUTH_FILESEC_NOACL deletes the ACL
// (xnu bsd/vfs/vfs_attrlist.c, setattrlist_internal). A file without an ACL
// stays as it is. A volume without ACL support (ENOTSUP) has none to
// remove.
func clearExtendedACL(path string, follow bool) error {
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
	opts := 0
	if !follow {
		opts = unix.FSOPT_NOFOLLOW
	}
	err := unix.Setattrlist(path, &attrs, buf, opts)
	if errors.Is(err, unix.ENOTSUP) || errors.Is(err, unix.EOPNOTSUPP) {
		return nil
	}
	return err
}
