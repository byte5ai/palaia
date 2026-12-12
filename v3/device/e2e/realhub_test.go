//go:build e2e

package e2e

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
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
// is never configuration; `palaia serve` refuses a config.yaml naming it. Locked mode on loopback and no
// owner account yet, so the dashboard API is open (the first-run gate) and
// the test acts as the owner without a sign-in.
type realHub struct {
	url, home, log string
	deviceID       string
	client         *http.Client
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
	config := fmt.Sprintf(`mode: locked
host: 127.0.0.1
port: %d
`, port)
	if err := os.WriteFile(filepath.Join(home, "config.yaml"), []byte(config), 0o600); err != nil {
		t.Fatal(err)
	}
	env := append(os.Environ(), "PALAIA_HOME="+home)

	// The first credential needs a backup password (SPEC-705).
	setPw := exec.Command(uv, append(uvRun, "python", "-c",
		"import sys; from pathlib import Path; from palaia_hub import backup_crypto; "+
			"backup_crypto.set_password(Path(sys.argv[1]), 'e2e backup password, long enough 7!')", home)...)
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
	h := &realHub{url: fmt.Sprintf("http://127.0.0.1:%d", port), home: home, log: logPath,
		client: &http.Client{Timeout: 30 * time.Second}}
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
