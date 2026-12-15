package cli

import (
	"bytes"
	"context"
	"errors"
	"path/filepath"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
	"github.com/byte5ai/palaia/v3/device/internal/hub"
	"github.com/byte5ai/palaia/v3/device/internal/keystore"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// signedInHere signs a device in to a fake hub the way `palaia signin` does
// and records it as kept in the keychain, which the test then controls.
func signedInHere(t *testing.T) (*fakehub.Hub, string) {
	t.Setenv(state.DirEnv, filepath.Join(t.TempDir(), "cfg"))
	h := fakehub.New()
	t.Cleanup(h.Close)
	c, err := hub.New(h.URL(), "")
	if err != nil {
		t.Fatal(err)
	}
	a, err := c.Authorize(context.Background(), "laptop", Platform())
	if err != nil {
		t.Fatal(err)
	}
	h.Approve(a.UserCode)
	tok, err := c.PollToken(context.Background(), a.DeviceCode)
	if err != nil {
		t.Fatal(err)
	}
	dev := &state.Device{Hub: c.Base, ID: tok.Device.ID, Name: "laptop", Platform: Platform(), KeyStore: keystore.KindKeychain}
	if err := state.Save(dev); err != nil {
		t.Fatal(err)
	}
	return h, tok.DeviceKey
}

func keychain(t *testing.T, load func(string, string) (string, error), del func(string, string) error) {
	oldLoad, oldDel := loadKey, deleteKey
	loadKey, deleteKey = load, del
	t.Cleanup(func() { loadKey, deleteKey = oldLoad, oldDel })
}

// Issue #934: a keychain that cannot be read now (locked, its service not
// running) changes nothing and says how to go on; it never reports a
// sign-out while the hub still accepts the key.
func TestSignoutWithAnUnreadableKeychainChangesNothing(t *testing.T) {
	h, key := signedInHere(t)
	deleted := false
	keychain(t,
		func(string, string) (string, error) { return "", errors.New("the keychain is locked") },
		func(string, string) error { deleted = true; return nil })
	var out bytes.Buffer
	err := signout(context.Background(), nil, &out)
	if err == nil || !strings.Contains(err.Error(), "still accepts") || !strings.Contains(err.Error(), "signout --local") {
		t.Fatalf("err = %v, out = %q", err, out.String())
	}
	if deleted || !h.Active(key) {
		t.Errorf("deleted=%v, hub still accepts the key=%v", deleted, h.Active(key))
	}
	if _, err := state.Load(); err != nil {
		t.Errorf("the sign-in record is gone: %v", err)
	}
	// After removing the device in the dashboard, --local forgets it here.
	if err := signout(context.Background(), []string{"--local"}, &out); err != nil {
		t.Fatal(err)
	}
	if !deleted || !strings.Contains(out.String(), "Your hub was not told") {
		t.Errorf("--local: deleted=%v out=%q", deleted, out.String())
	}
	if _, err := state.Load(); !errors.Is(err, state.ErrNotSignedIn) {
		t.Errorf("--local kept the sign-in: %v", err)
	}
}

// A keychain that cannot be written after the hub revoked the key: the
// revocation stands, and the error says the key could not be removed.
func TestSignoutSaysWhenTheKeyCannotBeRemoved(t *testing.T) {
	h, key := signedInHere(t)
	keychain(t,
		func(string, string) (string, error) { return key, nil },
		func(string, string) error { return errors.New("the keychain cannot be used right now") })
	var out bytes.Buffer
	err := signout(context.Background(), nil, &out)
	if err == nil || !strings.Contains(err.Error(), "no longer accepts") || !strings.Contains(err.Error(), "cannot remove") {
		t.Fatalf("err = %v", err)
	}
	if h.Active(key) {
		t.Error("the hub was not told")
	}
	if strings.Contains(out.String(), "is signed out") {
		t.Errorf("claimed a clean sign-out: %q", out.String())
	}
}
