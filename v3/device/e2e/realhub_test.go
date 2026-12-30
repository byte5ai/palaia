//go:build e2e

package e2e

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/cookiejar"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// realHub is the hub from this checkout, in a throwaway PALAIA_HOME, started
// through the hub's test entry point (server/tests/credentials/seam_hub.py):
// the production app as `palaia serve` builds it, with the credential
// gateway's test-only seam pointing the bound host at the fake API. The seam
// is never configuration; `palaia serve` refuses a config.yaml naming it.
// Locked mode on loopback with dashboard sign-in on and an owner account:
// credentials and devices are managed only by a signed-in owner (SPEC-705
// "Safety"), so the test signs in through the hub's own password form and
// sends the CSRF token on every change, as the dashboard does.
type realHub struct {
	url, home, log string
	deviceID       string
	client         *http.Client
}

const (
	ownerName     = "owner"
	ownerPassword = "e2e owner password, long enough 7!"
	csrfCookie    = "palaia_http_csrf"
	loginCookie   = "palaia_http_login_csrf"
	csrfHeader    = "X-Palaia-CSRF"
)

func (h *realHub) cookie(name string) string {
	u, _ := url.Parse(h.url)
	for _, c := range h.client.Jar.Cookies(u) {
		if c.Name == name {
			return c.Value
		}
	}
	return ""
}

// signIn signs the test in as the owner through `/oauth/login`.
func (h *realHub) signIn(t *testing.T) {
	t.Helper()
	resp, err := h.client.Get(h.url + "/oauth/login")
	if err != nil {
		t.Fatalf("GET /oauth/login: %v", err)
	}
	resp.Body.Close()
	form := url.Values{
		"username":   {ownerName},
		"password":   {ownerPassword},
		"csrf_token": {h.cookie(loginCookie)},
		"next":       {""},
	}
	resp, err = h.client.PostForm(h.url+"/oauth/login", form)
	if err != nil {
		t.Fatalf("POST /oauth/login: %v", err)
	}
	out, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != http.StatusFound && resp.StatusCode != http.StatusSeeOther {
		t.Fatalf("POST /oauth/login: %d %s", resp.StatusCode, out)
	}
}

func (h *realHub) URL() string { return h.url }

func (h *realHub) api(t *testing.T, method, path string, body any, want int) []byte {
	t.Helper()
	var rd io.Reader
	if body != nil {
		raw, _ := json.Marshal(body)
		rd = bytes.NewReader(raw)
	}
	req, _ := http.NewRequest(method, h.url+path, rd)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set(csrfHeader, h.cookie(csrfCookie))
	resp, err := h.client.Do(req)
	if err != nil {
		t.Fatalf("%s %s: %v", method, path, err)
	}
	defer resp.Body.Close()
	out, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != want {
		t.Fatalf("%s %s: %d %s", method, path, resp.StatusCode, out)
	}
	noCanary(t, method+" "+path+" response", string(out))
	return out
}

func (h *realHub) Approve(t *testing.T, code string) {
	h.api(t, "POST", "/api/devices/sign-ins/"+code+"/approve", nil, 200)
}

// Grant gives the signed-in device the credential, as the owner would on
// the credential's page.
func (h *realHub) Grant(t *testing.T, deviceID string) {
	h.deviceID = deviceID
	h.api(t, "PUT", "/api/credentials/"+credName+"/grants",
		map[string]any{"grants": []map[string]string{{"kind": "device", "id": deviceID}}}, 200)
}

func (h *realHub) RevokeDevices(t *testing.T) {
	h.api(t, "DELETE", "/api/devices/"+h.deviceID, nil, 204)
}

func freePort(t *testing.T) int {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	return ln.Addr().(*net.TCPAddr).Port
}

func startRealHub(t *testing.T, apiAddr string, caPEM []byte) hubUnderTest {
	uv, err := exec.LookPath("uv")
	if err != nil {
		missing(t, "uv (to run the hub)")
	}
	v3, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	// The Python the hub's CI and image use (v3-ci.yml `uv python install
	// 3.12`); a runner's newest Python may have no wheels for every
	// dependency yet.
	uvRun := []string{"run", "--python", "3.12", "--project", v3}
	home := t.TempDir()
	caFile := filepath.Join(home, "e2e-public-root.pem")
	if err := os.WriteFile(caFile, caPEM, 0o600); err != nil {
		t.Fatal(err)
	}
	port := freePort(t)
	hubURL := fmt.Sprintf("http://127.0.0.1:%d", port)
	config := fmt.Sprintf(`mode: locked
host: 127.0.0.1
port: %d
oauth:
  enabled: true
  issuer: %q
dashboard:
  require_sign_in: true
`, port, hubURL)
	if err := os.WriteFile(filepath.Join(home, "config.yaml"), []byte(config), 0o600); err != nil {
		t.Fatal(err)
	}
	env := append(os.Environ(), "PALAIA_HOME="+home)

	// The first credential needs a backup password (SPEC-705), and managing
	// credentials and devices needs the owner's account to sign in with.
	setPw := exec.Command(uv, append(uvRun, "python", "-c",
		"import sys, time; from pathlib import Path; from palaia_hub import backup_crypto; "+
			"from palaia_hub.oauth.login import set_owner_password; "+
			"from palaia_hub.oauth.store import OAuthStore; "+
			"home = Path(sys.argv[1]); "+
			"backup_crypto.set_password(home, 'e2e backup password, long enough 7!'); "+
			"store = OAuthStore(home); store.open(); "+
			"set_owner_password(store, sys.argv[2], sys.argv[3], now=int(time.time())); "+
			"store.close()", home, ownerName, ownerPassword)...)
	setPw.Env, setPw.Dir = env, v3
	if out, err := setPw.CombinedOutput(); err != nil {
		t.Fatalf("setting the backup password: %v\n%s", err, out)
	}

	logPath := filepath.Join(home, "hub.log")
	logFile, err := os.Create(logPath)
	if err != nil {
		t.Fatal(err)
	}
	serve := exec.Command(uv, append(uvRun, "python",
		filepath.Join(v3, "server", "tests", "credentials", "seam_hub.py"),
		"--override", boundHost+"="+apiAddr, "--extra-ca", caFile)...)
	serve.Env, serve.Dir = env, v3
	serve.Stdout, serve.Stderr = logFile, logFile
	if err := serve.Start(); err != nil {
		t.Fatal(err)
	}
	jar, _ := cookiejar.New(nil)
	// The sign-in answers with a redirect; the test only needs its cookies.
	h := &realHub{url: hubURL, home: home, log: logPath,
		client: &http.Client{
			Timeout:       30 * time.Second,
			Jar:           jar,
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		}}
	t.Cleanup(func() {
		_ = serve.Process.Kill()
		_, _ = serve.Process.Wait()
		_ = logFile.Close()
		raw, _ := os.ReadFile(logPath)
		// Canary: the hub's own log never holds the real value.
		noCanary(t, "the hub's log", string(raw))
		if t.Failed() {
			t.Logf("hub log:\n%s", raw)
		}
	})
	deadline := time.Now().Add(180 * time.Second)
	for {
		resp, err := http.Get(h.url + "/api/health")
		if err == nil {
			resp.Body.Close()
			if resp.StatusCode == 200 {
				break
			}
		}
		if time.Now().After(deadline) {
			raw, _ := os.ReadFile(logPath)
			t.Fatalf("the hub did not start:\n%s", raw)
		}
		time.Sleep(500 * time.Millisecond)
	}

	h.signIn(t)
	h.api(t, "POST", "/api/credentials", map[string]any{
		"name": credName, "preset": "higgsfield", "purpose": "Higgsfield API (e2e)",
	}, 201)
	out := h.api(t, "PUT", "/api/credentials/"+credName+"/value",
		map[string]any{"values": map[string]string{"key_id": realKeyID, "secret": realSecret}}, 200)
	if strings.Contains(string(out), realSecret) {
		t.Fatal("the hub echoed the value")
	}
	return h
}
