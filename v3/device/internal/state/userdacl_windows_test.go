//go:build windows

package state_test

import (
	"os"
	"path/filepath"
	"testing"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/keystore"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// B16: on Windows a file inherits its folder's DACL; mode 0600 does not
// keep anyone out. With a device folder other users may read, the fallback
// device key and the CA's private key must still be readable only by the
// user: a protected DACL with one entry, for the user.
func TestSecretsAreReadableOnlyByTheUserInAFolderOthersMayRead(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "palaia")
	if err := os.Mkdir(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	// Everyone may read the folder and whatever is created in it.
	everyoneReads(t, dir)
	t.Setenv(state.DirEnv, dir)
	t.Setenv(keystore.Env, keystore.KindFile)

	if _, err := keystore.Store("https://hub.example", "pld_canary"); err != nil {
		t.Fatal(err)
	}
	if _, _, err := devca.LoadOrCreate([]string{"api.example.com"}); err != nil {
		t.Fatal(err)
	}
	if err := state.Save(&state.Device{Hub: "https://hub.example", ID: "dev_1", KeyStore: keystore.KindFile}); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"device-key", "ca-key.pem", "device.json"} {
		onlyTheUser(t, filepath.Join(dir, name))
	}
	onlyTheUser(t, dir)
}

func everyoneReads(t *testing.T, path string) {
	t.Helper()
	sd, err := windows.GetNamedSecurityInfo(path, windows.SE_FILE_OBJECT, windows.DACL_SECURITY_INFORMATION)
	if err != nil {
		t.Fatal(err)
	}
	old, _, err := sd.DACL()
	if err != nil {
		t.Fatal(err)
	}
	everyone, err := windows.CreateWellKnownSid(windows.WinWorldSid)
	if err != nil {
		t.Fatal(err)
	}
	acl, err := windows.ACLFromEntries([]windows.EXPLICIT_ACCESS{{
		AccessPermissions: windows.GENERIC_READ,
		AccessMode:        windows.GRANT_ACCESS,
		Inheritance:       windows.SUB_CONTAINERS_AND_OBJECTS_INHERIT,
		Trustee: windows.TRUSTEE{
			TrusteeForm:  windows.TRUSTEE_IS_SID,
			TrusteeType:  windows.TRUSTEE_IS_WELL_KNOWN_GROUP,
			TrusteeValue: windows.TrusteeValueFromSID(everyone),
		},
	}}, old)
	if err != nil {
		t.Fatal(err)
	}
	if err := windows.SetNamedSecurityInfo(path, windows.SE_FILE_OBJECT, windows.DACL_SECURITY_INFORMATION, nil, nil, acl, nil); err != nil {
		t.Fatal(err)
	}
}

func onlyTheUser(t *testing.T, path string) {
	t.Helper()
	user, err := windows.GetCurrentProcessToken().GetTokenUser()
	if err != nil {
		t.Fatal(err)
	}
	sd, err := windows.GetNamedSecurityInfo(path, windows.SE_FILE_OBJECT, windows.DACL_SECURITY_INFORMATION)
	if err != nil {
		t.Fatal(err)
	}
	control, _, err := sd.Control()
	if err != nil {
		t.Fatal(err)
	}
	if control&windows.SE_DACL_PROTECTED == 0 {
		t.Errorf("%s inherits its folder's DACL: %s", path, sd)
	}
	acl, _, err := sd.DACL()
	if err != nil || acl == nil {
		t.Fatalf("%s: no DACL (%v), so everyone has access", path, err)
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
			t.Errorf("%s: %s may access it too: %s", path, sid, sd)
		}
	}
}
