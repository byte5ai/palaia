// Package run implements `palaia run`: it starts the local helper, builds
// the child's environment and trust files, runs the child, passes signals
// on and returns the child's exit code.
package run

import (
	"runtime"
	"slices"
	"sort"
	"strings"

	"github.com/byte5ai/palaia/v3/device/internal/hub"
)

// Files are the per-run trust files.
type Files struct {
	Bundle string // system roots + device CA
	CA     string // device CA only
	// CurlHome, Windows only: the per-run CURL_HOME whose .curlrc names
	// Bundle (see curlrc.go). Empty elsewhere.
	CurlHome string
}

// ChildEnv returns base with exactly these set (and nothing else changed):
// the proxy variables in both cases, the trust variables, NODE_USE_ENV_PROXY
// and the placeholders of every granted credential.
func ChildEnv(base []string, proxyURL string, f Files, creds []hub.Credential) []string {
	return childEnv(base, proxyURL, f, creds, runtime.GOOS == "windows")
}

// childEnv takes fold (Windows: variable names ignore case) as a parameter
// so tests cover both rules on any OS.
func childEnv(base []string, proxyURL string, f Files, creds []hub.Credential, fold bool) []string {
	set := map[string]string{
		"HTTPS_PROXY":         proxyURL,
		"https_proxy":         proxyURL,
		"SSL_CERT_FILE":       f.Bundle,
		"REQUESTS_CA_BUNDLE":  f.Bundle,
		"CURL_CA_BUNDLE":      f.Bundle,
		"NODE_EXTRA_CA_CERTS": f.CA,
		"NODE_USE_ENV_PROXY":  "1",
	}
	if f.CurlHome != "" {
		set["CURL_HOME"] = f.CurlHome
	}
	for _, c := range creds {
		for name, placeholder := range c.Env {
			if name != "" {
				set[name] = placeholder
			}
		}
	}
	key := func(s string) string {
		if fold {
			return strings.ToUpper(s)
		}
		return s
	}
	override := map[string]bool{}
	for name := range set {
		override[key(name)] = true
	}
	out := make([]string, 0, len(base)+len(set))
	for _, kv := range base {
		name, _, _ := strings.Cut(kv, "=")
		if override[key(name)] {
			continue
		}
		out = append(out, kv)
	}
	names := make([]string, 0, len(set))
	for name := range set {
		names = append(names, name)
	}
	sort.Strings(names)
	seen := map[string]bool{}
	for _, name := range names {
		// On Windows HTTPS_PROXY and https_proxy are one variable.
		if seen[key(name)] {
			continue
		}
		seen[key(name)] = true
		out = append(out, name+"="+set[name])
	}
	return slices.Clip(out)
}
