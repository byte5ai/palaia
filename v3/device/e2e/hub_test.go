//go:build e2e

package e2e

import (
	"os"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
)

// The credential every e2e run binds to the fake API. The values are
// canaries: they must never show up on the device.
const (
	credName    = "higgsfield-api"
	boundHost   = "api.higgsfield.ai"
	realKeyID   = "e2e-keyid-c4n4ry-31f7"
	realSecret  = "e2e-s3cret-c4n4ry-8a2d"
	placeholder = "palaia-higgsfield-api:palaia"
)

// hubUnderTest is the hub the device program talks to.
type hubUnderTest interface {
	URL() string
	Approve(t *testing.T, userCode string)
	RevokeDevices(t *testing.T)
	// Grant gives the signed-in device the credential.
	Grant(t *testing.T, deviceID string)
}

type fakeHub struct{ *fakehub.Hub }

func (f fakeHub) Approve(t *testing.T, code string) {
	if !f.Hub.Approve(code) {
		t.Fatalf("fake hub knows no code %s", code)
	}
}

func (f fakeHub) RevokeDevices(*testing.T) { f.RevokeAll() }

// Grant: the fake hub grants every credential to every device.
func (f fakeHub) Grant(*testing.T, string) {}

// startHub starts the hub PALAIA_E2E_HUB names: "fake" (default) or "real".
// apiAddr is where the bound host really listens; caPEM is the root its
// certificate chains to (the hub's test-only upstream seam).
func startHub(t *testing.T, apiAddr string, caPEM []byte) hubUnderTest {
	switch strings.ToLower(os.Getenv("PALAIA_E2E_HUB")) {
	case "", "fake":
		h := fakehub.New()
		t.Cleanup(h.Close)
		h.Credentials = []fakehub.Credential{{
			Name: credName, Purpose: "Higgsfield API (e2e)", Hosts: []string{boundHost},
			Env: map[string]string{
				"HF_KEY": placeholder, "HF_CREDENTIALS": placeholder,
				"HF_API_KEY": "palaia-higgsfield-api", "HF_API_SECRET": "palaia",
			},
			KeyID: realKeyID, Secret: realSecret,
		}}
		h.UpstreamAddr[boundHost] = apiAddr
		h.UpstreamCAs = poolOf(t, caPEM)
		return fakeHub{h}
	case "real":
		return startRealHub(t, apiAddr, caPEM)
	default:
		t.Fatalf("PALAIA_E2E_HUB=%q: use fake or real", os.Getenv("PALAIA_E2E_HUB"))
		return nil
	}
}
