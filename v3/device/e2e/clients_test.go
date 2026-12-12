//go:build e2e

package e2e

import (
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

// Pinned client versions: the ones SPEC-705's design check used.
const (
	pyHiggsfield   = "higgsfield-client==0.2.0"
	pyRequests     = "requests==2.34.2"
	nodeHiggsfield = "@higgsfield/client@0.2.6"
)

// client is one program the suite runs through `palaia run`.
type client struct {
	name string
	// api runs against the bound host; the arguments get the URL when the
	// client takes one (SDKs pick the host themselves).
	api func(url string) []string
	// get fetches any URL (storage host, forged-certificate host); nil when
	// the client cannot.
	get func(url string) []string
	// trustsBundle: the client trusts SSL_CERT_FILE's roots (Node does not:
	// it adds only NODE_EXTRA_CA_CERTS to its own roots).
	trustsBundle bool
	// header names the form the fake API must receive the real value in.
	header string
	dir    string
	// failsSafely: this client cannot trust the helper's CA from the
	// environment alone; it must fail without the real value going anywhere.
	failsSafely bool
}

func exe(name string) string {
	if runtime.GOOS == "windows" {
		return name + ".exe"
	}
	return name
}

// wanted reports whether PALAIA_E2E_CLIENTS selects name (default: all).
func wanted(name string) bool {
	sel := os.Getenv("PALAIA_E2E_CLIENTS")
	if sel == "" || sel == "all" {
		return true
	}
	for _, s := range strings.Split(sel, ",") {
		if strings.TrimSpace(s) == name || strings.HasPrefix(name, strings.TrimSpace(s)+"-") {
			return true
		}
	}
	return false
}

func missing(t *testing.T, what string) {
	t.Helper()
	if os.Getenv("PALAIA_E2E_STRICT") == "1" {
		t.Fatalf("%s is needed for this client and is missing", what)
	}
	t.Skipf("%s missing", what)
}

func run(t *testing.T, dir string, name string, args ...string) {
	t.Helper()
	cmd := exec.Command(name, args...)
	cmd.Dir = dir
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("%s %v: %v\n%s", name, args, err, out)
	}
}

func cacheDir(t *testing.T, sub string) string {
	base := os.Getenv("PALAIA_E2E_CACHE")
	if base == "" {
		base = filepath.Join(os.TempDir(), "palaia-e2e-cache")
	}
	d := filepath.Join(base, sub)
	if err := os.MkdirAll(d, 0o755); err != nil {
		t.Fatal(err)
	}
	return d
}

func srcDir(t *testing.T) string {
	wd, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	return filepath.Join(wd, "clients")
}

func pythonClients(t *testing.T) []client {
	dir := cacheDir(t, "python")
	py := filepath.Join(dir, "venv", "bin", "python")
	if runtime.GOOS == "windows" {
		py = filepath.Join(dir, "venv", "Scripts", "python.exe")
	}
	if _, err := os.Stat(py); err != nil {
		if uv, err := exec.LookPath("uv"); err == nil {
			run(t, dir, uv, "venv", "--python", "3.12", "venv")
			run(t, dir, uv, "pip", "install", "--python", py, pyHiggsfield, pyRequests)
		} else if p, err := exec.LookPath("python3"); err == nil {
			run(t, dir, p, "-m", "venv", "venv")
			run(t, dir, py, "-m", "pip", "install", "-q", pyHiggsfield, pyRequests)
		} else {
			missing(t, "Python (uv or python3)")
		}
	}
	src := srcDir(t)
	req := func(url string) []string { return []string{py, "-I", filepath.Join(src, "py_requests.py"), url} }
	return []client{
		{name: "python-sdk", api: func(string) []string { return []string{py, "-I", filepath.Join(src, "py_sdk.py")} }, trustsBundle: true, header: "authorization"},
		{name: "python-requests", api: req, get: req, trustsBundle: true, header: "authorization"},
	}
}

func nodeClients(t *testing.T) []client {
	node, err := exec.LookPath("node")
	if err != nil {
		missing(t, "Node")
	}
	npm, err := exec.LookPath("npm")
	if err != nil {
		missing(t, "npm")
	}
	dir := cacheDir(t, "node")
	if _, err := os.Stat(filepath.Join(dir, "node_modules", "@higgsfield", "client")); err != nil {
		run(t, dir, npm, "init", "-y")
		run(t, dir, npm, "install", "--no-audit", "--no-fund", nodeHiggsfield)
	}
	src := srcDir(t)
	for _, f := range []string{"node_sdk.js", "node_fetch.mjs"} {
		raw, err := os.ReadFile(filepath.Join(src, f))
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(dir, f), raw, 0o644); err != nil {
			t.Fatal(err)
		}
	}
	fetch := func(url string) []string { return []string{node, filepath.Join(dir, "node_fetch.mjs"), url} }
	return []client{
		{name: "node-sdk", api: func(string) []string { return []string{node, filepath.Join(dir, "node_sdk.js")} }, header: "hf-headers", dir: dir},
		{name: "node-fetch", api: fetch, get: fetch, header: "authorization", dir: dir},
	}
}

func curlClient(t *testing.T) []client {
	curl, err := exec.LookPath("curl")
	if err != nil {
		missing(t, "curl")
	}
	if runtime.GOOS == "windows" {
		// Windows' own curl.exe uses Schannel and ignores CURL_CA_BUNDLE;
		// palaia run hands it the bundle through CURL_HOME's .curlrc
		// (internal/run/curlrc.go). The header is built from the
		// environment inside PowerShell, so curl gets the placeholder from
		// where programs read it. `-q` first skips every curlrc: then the
		// request must fail without anything reaching the API.
		if out, err := exec.Command(curl, "--version").Output(); err == nil {
			t.Logf("%s", strings.SplitN(string(out), "\n", 2)[0])
		}
		ps := func(first string) func(url string) []string {
			return func(url string) []string {
				return []string{"powershell", "-NoProfile", "-Command",
					"Write-Output ('ENV HF_KEY=' + $env:HF_KEY); $a = & '" + curl + "' " + first + "-sS " +
						"-H ('Authorization: Key ' + $env:HF_KEY) '" + url + "' 2>&1; Write-Output ('ANSWER ' + ($a -join ' ')); exit $LASTEXITCODE"}
			}
		}
		return []client{
			{name: "curl", api: ps(""), get: ps(""), trustsBundle: true, header: "authorization"},
			{name: "curl-without-curlrc", api: ps("-q "), header: "authorization", failsSafely: true},
		}
	}
	c := func(url string) []string {
		return []string{"sh", "-c", `echo "ENV HF_KEY=$HF_KEY"; out=$("$0" -sS -H "Authorization: Key $HF_KEY" "$1" 2>&1); rc=$?; echo "ANSWER $out"; exit $rc`, curl, url}
	}
	return []client{{name: "curl", api: c, get: c, trustsBundle: true, header: "authorization"}}
}

func goClient(t *testing.T) []client {
	gobin, err := exec.LookPath("go")
	if err != nil {
		missing(t, "Go")
	}
	out := filepath.Join(cacheDir(t, "go"), exe("goclient"))
	run(t, ".", gobin, "build", "-o", out, "./clients/goclient")
	c := func(url string) []string { return []string{out, url} }
	return []client{{name: "go", api: c, get: c, trustsBundle: true, header: "authorization"}}
}

func rustClient(t *testing.T) []client {
	cargo, err := exec.LookPath("cargo")
	if err != nil {
		missing(t, "Rust (cargo)")
	}
	target := cacheDir(t, "rust-target")
	run(t, ".", cargo, "build", "--quiet", "--release", "--locked",
		"--manifest-path", filepath.Join("clients", "rustclient", "Cargo.toml"), "--target-dir", target)
	bin := filepath.Join(target, "release", exe("rustclient"))
	c := func(url string) []string { return []string{bin, url} }
	return []client{{name: "rust", api: c, get: c, trustsBundle: true, header: "authorization"}}
}

func allClients(t *testing.T) []client {
	var out []client
	for _, g := range []struct {
		name string
		f    func(*testing.T) []client
	}{
		{"python", pythonClients}, {"node", nodeClients}, {"curl", curlClient}, {"go", goClient}, {"rust", rustClient},
	} {
		if !wanted(g.name) {
			continue
		}
		var got []client
		ok := t.Run("setup-"+g.name, func(t *testing.T) { got = g.f(t) })
		if ok {
			out = append(out, got...)
		}
	}
	return out
}
