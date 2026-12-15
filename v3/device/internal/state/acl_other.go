//go:build !windows && !darwin

package state

import "os"

// clearExtendedACL: on Linux a POSIX ACL's named entries are limited by its
// mask, which chmod 0600 or 0700 sets to no access, so the mode bits alone
// make a file or folder private; nothing more to remove.
func clearExtendedACL(*os.File) error { return nil }
