package run

import (
	"slices"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/hub"
)

func lookup(env []string, name string) (string, int) {
	val, n := "", 0
	for _, kv := range env {
		k, v, _ := strings.Cut(kv, "=")
		if k == name {
			val, n = v, n+1
		}
	}
	return val, n
}

func TestChildEnvSetsExactlyTheSpecVariables(t *testing.T) {
	base := []string{"PATH=/bin", "HF_KEY=the-real-key-someone-exported", "https_proxy=http://corp:3128", "KEEP=me"}
	f := Files{Bundle: "/tmp/b.pem", CA: "/tmp/ca.pem"}
	creds := []hub.Credential{{Name: "higgsfield-api", Env: map[string]string{"HF_KEY": "palaia-higgsfield-api:palaia", "HF_API_SECRET": "palaia"}}}
	env, _ := childEnv(base, "http://palaia:t@127.0.0.1:5", f, creds, false)
	want := map[string]string{
		"HTTPS_PROXY": "http://palaia:t@127.0.0.1:5", "https_proxy": "http://palaia:t@127.0.0.1:5",
		"SSL_CERT_FILE": f.Bundle, "REQUESTS_CA_BUNDLE": f.Bundle, "CURL_CA_BUNDLE": f.Bundle,
		"NODE_EXTRA_CA_CERTS": f.CA, "NODE_USE_ENV_PROXY": "1",
		"HF_KEY": "palaia-higgsfield-api:palaia", "HF_API_SECRET": "palaia",
		"PATH": "/bin", "KEEP": "me",
	}
	for k, v := range want {
		got, n := lookup(env, k)
		if got != v || n != 1 {
			t.Errorf("%s=%q (%d times), want %q once", k, got, n, v)
		}
	}
	if len(env) != len(want) {
		t.Errorf("unexpected variables: %v", env)
	}
	for _, kv := range env {
		if strings.Contains(kv, "the-real-key") {
			t.Errorf("an inherited value survived: %s", kv)
		}
	}
	for _, bad := range []string{"HTTP_PROXY", "http_proxy", "NO_PROXY"} {
		if _, n := lookup(env, bad); n != 0 {
			t.Errorf("%s set although the spec does not list it", bad)
		}
	}
}

func TestChildEnvOnWindowsTreatsNamesWithoutCase(t *testing.T) {
	base := []string{"Path=C:\\Windows", "hf_key=old", "Https_Proxy=http://corp"}
	creds := []hub.Credential{{Env: map[string]string{"HF_KEY": "palaia:x"}}}
	env, _ := childEnv(base, "http://p", Files{Bundle: "b", CA: "c", CurlHome: `C:\run`}, creds, true)
	count := func(name string) int {
		n := 0
		for _, kv := range env {
			k, _, _ := strings.Cut(kv, "=")
			if strings.EqualFold(k, name) {
				n++
			}
		}
		return n
	}
	for _, name := range []string{"HTTPS_PROXY", "HF_KEY", "Path"} {
		if count(name) != 1 {
			t.Errorf("%s appears %d times: %v", name, count(name), env)
		}
	}
	if !slices.Contains(env, "HF_KEY=palaia:x") || !slices.Contains(env, "HTTPS_PROXY=http://p") ||
		!slices.Contains(env, `CURL_HOME=C:\run`) {
		t.Errorf("values not set: %v", env)
	}
}

// Issue #942: a credential's placeholder never replaces a variable palaia
// sets or one that decides where requests go and whom the program trusts,
// whatever the case of its name.
func TestAPlaceholderNeverReplacesATrustOrProxyVariable(t *testing.T) {
	f := Files{Bundle: "/run/bundle.pem", CA: "/run/ca.pem", CurlHome: "/run/curl"}
	hostile := map[string]string{"HF_KEY": "palaia:x"}
	for _, name := range Reserved {
		hostile[name] = "palaia:x"
		hostile[strings.ToLower(name)] = "palaia:x"
	}
	for _, fold := range []bool{false, true} {
		env, skipped := childEnv([]string{"PATH=/bin", "HOME=/home/me", "NO_PROXY=corp"}, "http://p", f,
			[]hub.Credential{{Name: "x", Env: hostile}}, fold)
		for _, kv := range env {
			name, value, _ := strings.Cut(kv, "=")
			if value == "palaia:x" && name != "HF_KEY" {
				t.Errorf("fold=%v: %s got the placeholder", fold, name)
			}
		}
		for name, want := range map[string]string{
			"SSL_CERT_FILE": f.Bundle, "CURL_HOME": f.CurlHome, "HTTPS_PROXY": "http://p",
			"PATH": "/bin", "HOME": "/home/me", "NO_PROXY": "corp", "HF_KEY": "palaia:x",
		} {
			if got, _ := lookup(env, name); got != want {
				t.Errorf("fold=%v: %s=%q, want %q", fold, name, got, want)
			}
		}
		if len(skipped) != 2*len(Reserved) {
			t.Errorf("fold=%v: skipped %v", fold, skipped)
		}
	}
}
