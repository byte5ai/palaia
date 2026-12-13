//go:build windows

package dacltest

import (
	"os"
	"testing"
	"unsafe"

	"golang.org/x/sys/windows"
)

// EveryoneReads adds an explicit ACE that lets Everyone read path (and, for
// a folder, whatever is created inside it) to the DACL path has now, the
// way a key file from an earlier version or one copied in by hand may look.
func EveryoneReads(t *testing.T, path string) {
	t.Helper()
	everyone, err := windows.CreateWellKnownSid(windows.WinWorldSid)
	if err != nil {
		t.Fatal(err)
	}
	addACE(t, path, windows.EXPLICIT_ACCESS{
		AccessPermissions: windows.GENERIC_READ,
		AccessMode:        windows.GRANT_ACCESS,
		Inheritance:       inheritance(t, path),
		Trustee: windows.TRUSTEE{
			TrusteeForm:  windows.TRUSTEE_IS_SID,
			TrusteeType:  windows.TRUSTEE_IS_WELL_KNOWN_GROUP,
			TrusteeValue: windows.TrusteeValueFromSID(everyone),
		},
	})
	if !MayBeOpenedByOthers(t, path) {
		t.Fatalf("%s: the broad DACL did not take", path)
	}
}

// OwnerCannotChangeDACL denies the owner (OWNER RIGHTS) the right to change
// path's DACL, so palaia cannot restrict it.
func OwnerCannotChangeDACL(t *testing.T, path string) {
	t.Helper()
	ownerRights, err := windows.StringToSid("S-1-3-4")
	if err != nil {
		t.Fatal(err)
	}
	addACE(t, path, windows.EXPLICIT_ACCESS{
		AccessPermissions: windows.WRITE_DAC,
		AccessMode:        windows.DENY_ACCESS,
		Inheritance:       windows.NO_INHERITANCE,
		Trustee: windows.TRUSTEE{
			TrusteeForm:  windows.TRUSTEE_IS_SID,
			TrusteeType:  windows.TRUSTEE_IS_WELL_KNOWN_GROUP,
			TrusteeValue: windows.TrusteeValueFromSID(ownerRights),
		},
	})
}

func inheritance(t *testing.T, path string) uint32 {
	t.Helper()
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if info.IsDir() {
		return windows.SUB_CONTAINERS_AND_OBJECTS_INHERIT
	}
	return windows.NO_INHERITANCE
}

func addACE(t *testing.T, path string, entry windows.EXPLICIT_ACCESS) {
	t.Helper()
	sd, err := windows.GetNamedSecurityInfo(path, windows.SE_FILE_OBJECT, windows.DACL_SECURITY_INFORMATION)
	if err != nil {
		t.Fatal(err)
	}
	old, _, err := sd.DACL()
	if err != nil {
		t.Fatal(err)
	}
	acl, err := windows.ACLFromEntries([]windows.EXPLICIT_ACCESS{entry}, old)
	if err != nil {
		t.Fatal(err)
	}
	if err := windows.SetNamedSecurityInfo(path, windows.SE_FILE_OBJECT, windows.DACL_SECURITY_INFORMATION, nil, nil, acl, nil); err != nil {
		t.Fatal(err)
	}
}

// MayBeOpenedByOthers reports whether path's DACL lets anyone but the user
// in, or is missing (which lets everyone in).
func MayBeOpenedByOthers(t *testing.T, path string) bool {
	t.Helper()
	return len(problems(t, path)) > 0
}

// OnlyTheUser fails the test unless path has a protected DACL whose only
// allowing entries are for the user running the test.
func OnlyTheUser(t *testing.T, path string) {
	t.Helper()
	for _, p := range problems(t, path) {
		t.Errorf("%s: %s", path, p)
	}
}

func problems(t *testing.T, path string) []string {
	t.Helper()
	user, err := windows.GetCurrentProcessToken().GetTokenUser()
	if err != nil {
		t.Fatal(err)
	}
	sd, err := windows.GetNamedSecurityInfo(path, windows.SE_FILE_OBJECT, windows.DACL_SECURITY_INFORMATION)
	if err != nil {
		t.Fatal(err)
	}
	var out []string
	control, _, err := sd.Control()
	if err != nil {
		t.Fatal(err)
	}
	if control&windows.SE_DACL_PROTECTED == 0 {
		out = append(out, "inherits its folder's DACL: "+sd.String())
	}
	acl, _, err := sd.DACL()
	if err != nil || acl == nil {
		return append(out, "no DACL, so everyone has access")
	}
	for i := uint32(0); i < uint32(acl.AceCount); i++ {
		var ace *windows.ACCESS_ALLOWED_ACE
		if err := windows.GetAce(acl, i, &ace); err != nil {
			t.Fatal(err)
		}
		if ace.Header.AceType != windows.ACCESS_ALLOWED_ACE_TYPE {
			continue
		}
		sid := (*windows.SID)(unsafe.Pointer(&ace.SidStart))
		if !sid.Equals(user.User.Sid) {
			out = append(out, sid.String()+" may access it too: "+sd.String())
		}
	}
	return out
}
