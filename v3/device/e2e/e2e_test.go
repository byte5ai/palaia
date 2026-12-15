//go:build e2e

// Package e2e runs the real `palaia` binary against a hub (the fake from
// the build contract, or the real hub with PALAIA_E2E_HUB=real) and real
// HTTP clients: SPEC-705's acceptance criteria for programs on a device.
//
//	go test -tags e2e ./e2e/ -v
//
// PALAIA_E2E_CLIENTS=curl,python,node picks clients (default all: python,
// node, curl, go, rust); PALAIA_E2E_STRICT=1 fails instead of skipping a
// client whose runtime is missing. The binary is built with the e2etest
// tag: its helper reaches the test-only host names (unbound storage host,
// forged certificates) through PALAIA_E2E_RESOLVE, on every OS, without a
// hosts file or DNS.
package e2e

import (
	"bufio"
	"bytes"
	"crypto/x509"
	"encoding/json"
	"io/fs"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

var palaiaBin string

func TestMain(m *testing.M) {
	dir, err := os.MkdirTemp("", "palaia-e2e-bin-")
	if err != nil {
		panic(err)
	}
	palaiaBin = filepath.Join(dir, exe("palaia"))
	build := exec.Command("go", "build", "-tags", "e2etest", "-o", palaiaBin, "../cmd/palaia")
	build.Stdout, build.Stderr = os.Stdout, os.Stderr
	if err := build.Run(); err != nil {
		panic("building palaia: " + err.Error())
	}
	code := m.Run()
	_ = os.RemoveAll(dir)
	os.Exit(code)
}

func poolOf(t *testing.T, caPEM []byte) *x509.CertPool {
	p := x509.NewCertPool()
	if !p.AppendCertsFromPEM(caPEM) {
		t.Fatal("bad CA PEM")
	}
	return p
}

// device is one signed-in device: its own HOME and config folder.
type device struct {
	home, cfg string
	env       []string
}

func newDevice(t *testing.T, rootsFile string) *device {
	home := t.TempDir()
	d := &device{home: home, cfg: filepath.Join(home, "palaia-config")}
	keep := []string{"PATH", "Path", "SYSTEMROOT", "SystemRoot", "TEMP", "TMP", "TMPDIR", "COMSPEC", "PATHEXT",
		"WINDIR", "LANG", "LC_ALL", "PROGRAMFILES", "LOCALAPPDATA", "USERPROFILE", "GOCACHE", "GOPATH", "GOMODCACHE",
		"CARGO_HOME", "RUSTUP_HOME", "UV_CACHE_DIR", "XDG_RUNTIME_DIR"}
	for _, k := range keep {
		if v, ok := os.LookupEnv(k); ok {
			d.env = append(d.env, k+"="+v)
		}
	}
	d.env = append(d.env,
		"HOME="+home, "XDG_CONFIG_HOME="+filepath.Join(home, ".config"), "APPDATA="+filepath.Join(home, "AppData"),
		state.DirEnv+"="+d.cfg, "PALAIA_KEYSTORE=file", "PALAIA_NO_BROWSER=1",
		// The test-only names live on this machine (internal/run/dial_e2etest.go).
		"PALAIA_E2E_RESOLVE="+strings.Join([]string{
			storageHost + "=127.0.0.1", controlHost + "=127.0.0.1", evilHost + "=127.0.0.1", subHost + "=127.0.0.1",
		}, ","),
		// The device's "system roots" are the test PKI's root.
		"SSL_CERT_FILE="+rootsFile,
	)
	return d
}

func (d *device) cmd(args ...string) *exec.Cmd {
	c := exec.Command(palaiaBin, args...)
	c.Env = d.env
	c.Dir = d.home
	return c
}

var codeRE = regexp.MustCompile(`(?:enter|confirm) the code ([A-Z0-9]{4}-[A-Z0-9]{4})`)

func (d *device) signin(t *testing.T, hub hubUnderTest) {
	t.Helper()
	c := d.cmd("signin", "--hub", hub.URL(), "--name", "e2e-device")
	out, err := c.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	var errBuf bytes.Buffer
	c.Stderr = &errBuf
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	var all strings.Builder
	sc := bufio.NewScanner(out)
	approved := false
	for sc.Scan() {
		line := sc.Text()
		all.WriteString(line + "\n")
		if m := codeRE.FindStringSubmatch(line); m != nil && !approved {
			hub.Approve(t, m[1])
			approved = true
		}
	}
	done := make(chan error, 1)
	go func() { done <- c.Wait() }()
	select {
	case err := <-done:
		if err != nil || !approved {
			t.Fatalf("signin failed (%v):\n%s\n%s", err, all.String(), errBuf.String())
		}
	case <-time.After(60 * time.Second):
		_ = c.Process.Kill()
		t.Fatalf("signin hung:\n%s", all.String())
	}
	if !strings.Contains(all.String(), "This device is signed in") {
		t.Fatalf("signin output:\n%s", all.String())
	}
}

type result struct {
	code           int
	stdout, stderr string
}

func (d *device) run(t *testing.T, dir string, extraEnv []string, args ...string) result {
	t.Helper()
	c := d.cmd(append([]string{"run", "--"}, args...)...)
	c.Env = append(c.Env, extraEnv...)
	if dir != "" {
		c.Dir = dir
	}
	var o, e bytes.Buffer
	c.Stdout, c.Stderr = &o, &e
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- c.Wait() }()
	select {
	case <-done:
	case <-time.After(120 * time.Second):
		_ = c.Process.Kill()
		t.Fatalf("palaia run hung: %v\n%s\n%s", args, o.String(), e.String())
	}
	return result{c.ProcessState.ExitCode(), o.String(), e.String()}
}

// noCanary fails when a real value shows up in text.
func noCanary(t *testing.T, where, text string) {
	t.Helper()
	for _, v := range []string{realKeyID, realSecret} {
		if strings.Contains(text, v) {
			t.Errorf("%s contains the real credential value %q", where, v)
		}
	}
}

// Host names only the helper resolves (to this machine, through
// PALAIA_E2E_RESOLVE); ".test" never resolves anywhere else (RFC 6761), so
// a client that skipped the helper could not reach them. subHost is a
// subdomain of the bound host: the device CA's name constraints must
// exclude it (B15).
const (
	storageHost = "storage.palaia-e2e.test"
	controlHost = "control.palaia-e2e.test"
	evilHost    = "evil.palaia-e2e.test"
	subHost     = "evil." + boundHost
)

func TestDeviceProgram(t *testing.T) {
	pki := newTestCA(t)
	rootsFile := filepath.Join(t.TempDir(), "roots.pem")
	if err := os.WriteFile(rootsFile, pki.pem, 0o644); err != nil {
		t.Fatal(err)
	}
	api, apiSeen := fakeAPI(t, pki, boundHost)
	hub := startHub(t, api.Listener.Addr().String(), pki.pem)

	clients := allClients(t)
	if len(clients) == 0 {
		t.Fatal("no client could be set up")
	}

	dev := newDevice(t, rootsFile)
	dev.signin(t, hub)
	var signedIn state.Device
	if raw, err := os.ReadFile(filepath.Join(dev.cfg, "device.json")); err != nil || json.Unmarshal(raw, &signedIn) != nil || signedIn.ID == "" {
		t.Fatalf("no device id after signin: %v", err)
	}
	hub.Grant(t, signedIn.ID)

	t.Run("environment shows only placeholders", func(t *testing.T) {
		var args []string
		if runtime.GOOS == "windows" {
			args = []string{"cmd", "/c", "set"}
		} else {
			args = []string{"env"}
		}
		r := dev.run(t, "", nil, args...)
		if r.code != 0 {
			t.Fatalf("exit %d: %s", r.code, r.stderr)
		}
		env := map[string]string{}
		for _, line := range strings.Split(strings.ReplaceAll(r.stdout, "\r\n", "\n"), "\n") {
			k, v, _ := strings.Cut(line, "=")
			env[strings.ToUpper(k)] = v
		}
		for k, want := range map[string]string{
			"HF_KEY": placeholder, "HF_CREDENTIALS": placeholder,
			"HF_API_KEY": "palaia-higgsfield-api", "HF_API_SECRET": "palaia", "NODE_USE_ENV_PROXY": "1",
		} {
			if env[k] != want {
				t.Errorf("%s=%q, want %q", k, env[k], want)
			}
		}
		proxy := env["HTTPS_PROXY"]
		if !regexp.MustCompile(`^http://palaia:[0-9a-f]{48}@127\.0\.0\.1:\d+$`).MatchString(proxy) {
			t.Errorf("HTTPS_PROXY=%q", proxy)
		}
		if runtime.GOOS != "windows" && !strings.Contains(r.stdout, "\nhttps_proxy="+proxy) {
			t.Errorf("https_proxy missing or different:\n%s", r.stdout)
		}
		bundle := env["SSL_CERT_FILE"]
		if bundle == "" || env["REQUESTS_CA_BUNDLE"] != bundle || env["CURL_CA_BUNDLE"] != bundle {
			t.Errorf("trust bundle variables differ: %q %q %q", bundle, env["REQUESTS_CA_BUNDLE"], env["CURL_CA_BUNDLE"])
		}
		if env["NODE_EXTRA_CA_CERTS"] == "" || env["NODE_EXTRA_CA_CERTS"] == bundle {
			t.Errorf("NODE_EXTRA_CA_CERTS=%q", env["NODE_EXTRA_CA_CERTS"])
		}
		// Windows only: curl.exe gets the bundle through CURL_HOME's .curlrc.
		if (runtime.GOOS == "windows") != (env["CURL_HOME"] != "") {
			t.Errorf("CURL_HOME=%q on %s", env["CURL_HOME"], runtime.GOOS)
		}
		// The trust files exist only while the run lasts.
		for _, f := range []string{bundle, env["NODE_EXTRA_CA_CERTS"], env["CURL_HOME"]} {
			if f == "" {
				continue
			}
			if _, err := os.Stat(f); !os.IsNotExist(err) {
				t.Errorf("%s still exists after the run (%v)", f, err)
			}
		}
		noCanary(t, "the environment", r.stdout)
	})

	for _, c := range clients {
		t.Run("api/"+c.name, func(t *testing.T) {
			before := apiSeen.count()
			r := dev.run(t, c.dir, nil, c.api("https://"+boundHost+"/v1/motions")...)
			noCanary(t, "the program's output", r.stdout+r.stderr)
			if c.failsSafely {
				if r.code == 0 || strings.Contains(r.stdout, apiMarker) || apiSeen.count() != before {
					t.Fatalf("expected a refused TLS connection and no request upstream: exit %d\n%s", r.code, r.stdout)
				}
				t.Logf("fails safely: %s", firstLine(r.stdout, "ANSWER", "ERROR"))
				return
			}
			if r.code != 0 {
				t.Fatalf("exit %d\nstdout:\n%s\nstderr:\n%s", r.code, r.stdout, r.stderr)
			}
			if !strings.Contains(r.stdout, "ENV HF_KEY="+placeholder) {
				t.Errorf("the program did not see the placeholder:\n%s", r.stdout)
			}
			if !strings.Contains(r.stdout, apiMarker) {
				t.Errorf("the program did not get the fake API's answer:\n%s", r.stdout)
			}
			got := apiSeen.all()[before:]
			if len(got) == 0 {
				t.Fatal("the fake API saw no request")
			}
			for _, s := range got {
				for name, vals := range s.Header {
					for _, v := range vals {
						if strings.Contains(v, "palaia") {
							t.Errorf("the fake API got a placeholder in %s: %q", name, v)
						}
					}
				}
				switch c.header {
				case "authorization":
					if want := "Key " + realKeyID + ":" + realSecret; s.Header.Get("Authorization") != want {
						t.Errorf("%s %s: Authorization=%q, want the real value", s.Method, s.Path, s.Header.Get("Authorization"))
					}
				case "hf-headers":
					if s.Header.Get("hf-api-key") != realKeyID || s.Header.Get("hf-secret") != realSecret {
						t.Errorf("%s %s: hf-api-key/hf-secret not the real values: %v", s.Method, s.Path, s.Header)
					}
				}
			}
		})
	}

	t.Run("a curlrc of the person still applies", func(t *testing.T) {
		var curl *client
		for i := range clients {
			if clients[i].name == "curl" {
				curl = &clients[i]
			}
		}
		if curl == nil {
			t.Skip("curl not selected")
		}
		// The test device sets XDG_CONFIG_HOME; with it set, curl looks for
		// ".curlrc" (never "_curlrc") in HOME (src/tool_findfile.c), and so
		// does palaia's lookup (unit-tested in internal/run).
		own := filepath.Join(dev.home, ".curlrc")
		if err := os.WriteFile(own, []byte("header = \"X-Own-Curlrc: applied\"\n"), 0o600); err != nil {
			t.Fatal(err)
		}
		defer os.Remove(own)
		before := apiSeen.count()
		r := dev.run(t, "", nil, curl.api("https://"+boundHost+"/v1/motions")...)
		if r.code != 0 || !strings.Contains(r.stdout, apiMarker) {
			t.Fatalf("exit %d\n%s\n%s", r.code, r.stdout, r.stderr)
		}
		got := apiSeen.all()[before:]
		if len(got) != 1 || got[0].Header.Get("X-Own-Curlrc") != "applied" {
			t.Errorf("the own curlrc did not apply: %+v", got)
		}
	})

	t.Run("unbound host bypasses the gateway", func(t *testing.T) {
		storage, storageSeen := plainTLSServer(t, pki.leaf(t, storageHost), "storage-answer-77")
		url := "https://" + storageHost + ":" + port(storage) + "/bucket/object"
		for _, c := range clients {
			if c.get == nil || !c.trustsBundle {
				continue
			}
			t.Run(c.name, func(t *testing.T) {
				before, apiBefore := storageSeen.count(), apiSeen.count()
				r := dev.run(t, c.dir, nil, c.get(url)...)
				if r.code != 0 || !strings.Contains(r.stdout, "storage-answer-77") {
					t.Fatalf("exit %d\n%s\n%s", r.code, r.stdout, r.stderr)
				}
				got := storageSeen.all()[before:]
				if len(got) != 1 {
					t.Fatalf("storage saw %d requests", len(got))
				}
				host, _, _ := net.SplitHostPort(got[0].RemoteAddr)
				if ip := net.ParseIP(host); ip == nil || !ip.IsLoopback() {
					t.Errorf("storage saw the request from %s", got[0].RemoteAddr)
				}
				for name := range got[0].Header {
					if strings.HasPrefix(strings.ToLower(name), "x-palaia") {
						t.Errorf("storage got hub header %s", name)
					}
				}
				// Untouched: the program's own header, placeholder and all.
				if got[0].Header.Get("Authorization") != "Key "+placeholder {
					t.Errorf("storage got Authorization=%q", got[0].Header.Get("Authorization"))
				}
				if apiSeen.count() != apiBefore {
					t.Error("the bound API saw a request meant for storage")
				}
				if fh, ok := hub.(fakeHub); ok {
					for _, f := range fh.Forwards() {
						if strings.Contains(f.Target, storageHost) {
							t.Errorf("the hub forwarded %s", f.Target)
						}
					}
				}
			})
		}
	})

	// A stolen device CA key forges a certificate: for any other host (it is
	// outside the permitted names), and for a subdomain of the bound host
	// (excluded, B15). Every client must refuse both, natively.
	for _, forgedHost := range []string{evilHost, subHost} {
		t.Run("forged certificate outside the name constraints is rejected/"+forgedHost, func(t *testing.T) {
			// Load the device's own CA (and key) from its config folder.
			t.Setenv(state.DirEnv, dev.cfg)
			ca, created, err := devca.LoadOrCreate([]string{boundHost})
			if err != nil || created {
				t.Fatalf("device CA: created=%v err=%v", created, err)
			}
			// The forger publishes a revocation list too, so a client that
			// checks revocation (Schannel) can refuse only for the name.
			crlBase := serveCRL(t, func() ([]byte, error) {
				der, _, err := ca.CRL(devca.CRLPath(0), time.Now())
				return der, err
			})
			ca.CRLBase = crlBase
			forgedLeaf, err := ca.Sign(forgedHost, time.Now())
			if err != nil {
				t.Fatal(err)
			}
			forged, forgedSeen := plainTLSServer(t, *forgedLeaf, "forged-answer")
			control, _ := plainTLSServer(t, pki.leaf(t, controlHost), "control-answer")
			for _, c := range clients {
				if c.get == nil {
					continue
				}
				t.Run(c.name, func(t *testing.T) {
					if c.trustsBundle {
						// Control: the same route with a certificate from a
						// trusted root works, so a refusal below is the
						// name constraint and nothing else.
						r := dev.run(t, c.dir, nil, c.get("https://"+controlHost+":"+port(control)+"/")...)
						if r.code != 0 || !strings.Contains(r.stdout, "control-answer") {
							t.Fatalf("control failed: exit %d\n%s\n%s", r.code, r.stdout, r.stderr)
						}
					}
					before := forgedSeen.count()
					r := dev.run(t, c.dir, nil, c.get("https://"+forgedHost+":"+port(forged)+"/")...)
					if r.code == 0 || strings.Contains(r.stdout, "forged-answer") || forgedSeen.count() != before {
						t.Fatalf("the forged certificate was accepted: exit %d\n%s\n%s", r.code, r.stdout, r.stderr)
					}
					why := firstLine(r.stdout, "ERROR", "ANSWER")
					// Schannel (curl on Windows) names only the chain's trust
					// status bits: 0x00004000 CERT_TRUST_HAS_NOT_PERMITTED_NAME_CONSTRAINT,
					// 0x00008000 CERT_TRUST_HAS_EXCLUDED_NAME_CONSTRAINT (wincrypt.h).
					if !regexp.MustCompile(`(?i)subtree|constraint|not permitted|schannel: error 0x0000[48]000\b`).MatchString(why) {
						t.Errorf("refused, but not for the name constraint: %s", why)
					}
					t.Logf("refused as expected: %s", why)
				})
			}
		})
	}

	// B17: the service's answer breaks off after it started. The hub ends
	// its stream without a clean end, the helper passes that on, and every
	// client sees a failed request, never a short answer it takes as whole.
	t.Run("an answer that breaks off reaches the program broken", func(t *testing.T) {
		for _, c := range clients {
			if c.get == nil {
				continue
			}
			t.Run(c.name, func(t *testing.T) {
				r := dev.run(t, c.dir, nil, c.get("https://"+boundHost+"/e2e/truncated")...)
				if r.code == 0 {
					t.Fatalf("the program took a broken answer as complete:\n%s\n%s", r.stdout, r.stderr)
				}
				t.Logf("failed as expected (exit %d): %s", r.code, firstLine(r.stdout, "ERROR", "ANSWER"))
			})
		}
	})

	t.Run("no real value on the device", func(t *testing.T) {
		var scanned int
		_ = filepath.WalkDir(dev.home, func(p string, d fs.DirEntry, err error) error {
			if err != nil || d.IsDir() {
				return nil
			}
			raw, err := os.ReadFile(p)
			if err == nil {
				scanned++
				noCanary(t, p, string(raw))
			}
			return nil
		})
		if scanned == 0 {
			t.Fatal("scanned no files")
		}
		if runtime.GOOS != "windows" {
			info, err := os.Stat(filepath.Join(dev.cfg, "ca-key.pem"))
			if err != nil || info.Mode().Perm() != 0o600 {
				t.Errorf("ca-key.pem mode: %v %v", info, err)
			}
			info, err = os.Stat(filepath.Join(dev.cfg, "device-key"))
			if err != nil || info.Mode().Perm() != 0o600 {
				t.Errorf("device-key mode: %v %v", info, err)
			}
		}
	})

	t.Run("a revoked device is refused at once", func(t *testing.T) {
		hub.RevokeDevices(t)
		r := dev.run(t, "", nil, "go", "version")
		if r.code != 125 || !strings.Contains(r.stderr, "palaia signin") {
			t.Fatalf("exit %d\n%s", r.code, r.stderr)
		}
	})
}

func firstLine(s string, prefixes ...string) string {
	for _, line := range strings.Split(s, "\n") {
		for _, p := range prefixes {
			if strings.HasPrefix(line, p) {
				return line
			}
		}
	}
	return strings.TrimSpace(s)
}
