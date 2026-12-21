// Package fakehub is a stand-in for the palaia hub's device endpoints,
// written from the SPEC-705 build contract. The e2e suite runs against it
// and against the real hub; unit tests of the device program use it too.
// It is test code only and never part of the `palaia` binary.
package fakehub

import (
	"context"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"time"
)

// Credential is what the fake hub keeps for one credential.
type Credential struct {
	Name    string
	Purpose string
	Hosts   []string
	Env     map[string]string
	// KeyID and Secret are the real values. The hub replaces the
	// Higgsfield forms: `Authorization: Key <id>:<secret>` and the
	// `hf-api-key` / `hf-secret` headers.
	KeyID, Secret string
}

// Forwarded is one request the hub sent upstream (for assertions).
type Forwarded struct {
	Method, Target string
	DeviceKey      string
}

// Hub is the fake.
type Hub struct {
	Server      *httptest.Server
	url         string
	Credentials []Credential
	// Upstream resolves bound hosts to a local address and trusts RootCAs.
	UpstreamAddr map[string]string
	UpstreamCAs  *x509.CertPool

	mu        sync.Mutex
	noLink    bool
	codes     map[string]*pending // device_code →
	keys      map[string]string   // device key → device id
	revoked   map[string]bool
	forwarded []Forwarded
	agents    *Agents
}

type pending struct {
	userCode, name, platform string
	approved, denied, used   bool
	expires                  time.Time
	polls                    int
}

// New starts a fake hub on plain HTTP on 127.0.0.1 (allowed for loopback).
func New() *Hub {
	h := &Hub{codes: map[string]*pending{}, keys: map[string]string{}, revoked: map[string]bool{}, UpstreamAddr: map[string]string{}}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /gateway/v1/device/authorize", h.authorize)
	mux.HandleFunc("POST /gateway/v1/device/token", h.token)
	mux.HandleFunc("POST /gateway/v1/device/signout", h.signout)
	mux.HandleFunc("GET /gateway/v1/config", h.config)
	mux.HandleFunc("/gateway/v1/forward", h.forward)
	mux.HandleFunc("POST /gateway/v1/agents/briefing", h.agentsBriefing)
	mux.HandleFunc("POST /gateway/v1/agents/sync", h.agentsSync)
	mux.HandleFunc("POST /gateway/v1/agents/report", h.agentsReport)
	mux.HandleFunc("/confirm", func(w http.ResponseWriter, r *http.Request) { io.WriteString(w, "confirm page") })
	h.Server = httptest.NewUnstartedServer(mux)
	h.url = "http://" + h.Server.Listener.Addr().String()
	h.Server.Start()
	return h
}

// URL is the hub's address.
func (h *Hub) URL() string { return h.url }

// Close stops it.
func (h *Hub) Close() { h.Server.Close() }

func randomString(n int) string {
	b := make([]byte, n)
	_, _ = rand.Read(b)
	return base64.RawURLEncoding.EncodeToString(b)
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func (h *Hub) authorize(w http.ResponseWriter, r *http.Request) {
	var in struct{ Name, Platform string }
	_ = json.NewDecoder(r.Body).Decode(&in)
	code := randomString(24)
	letters := strings.ToUpper(strings.NewReplacer("-", "A", "_", "B").Replace(randomString(6)))[:8]
	user := letters[:4] + "-" + letters[4:]
	h.mu.Lock()
	h.codes[code] = &pending{userCode: user, name: in.Name, platform: in.Platform, expires: time.Now().Add(10 * time.Minute)}
	noLink := h.noLink
	h.mu.Unlock()
	if noLink {
		writeJSON(w, 200, map[string]any{
			"device_code": code, "user_code": user,
			"verification_uri": "", "verification_uri_complete": "",
			"message":    "Open your palaia dashboard, go to Settings › Devices and confirm the code " + user + ".",
			"expires_in": 600, "interval": 1,
		})
		return
	}
	writeJSON(w, 200, map[string]any{
		"device_code": code, "user_code": user,
		"verification_uri":          h.URL() + "/confirm",
		"verification_uri_complete": h.URL() + "/confirm?code=" + user,
		"expires_in":                600, "interval": 1,
	})
}

// WithoutConfirmLink makes the hub answer sign-ins as one that knows no
// trusted address of its dashboard: both links empty, a message instead.
func (h *Hub) WithoutConfirmLink() {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.noLink = true
}

// Approve approves the sign-in with this user code, as the owner would.
func (h *Hub) Approve(userCode string) bool { return h.decide(userCode, true) }

// Deny denies it.
func (h *Hub) Deny(userCode string) bool { return h.decide(userCode, false) }

func (h *Hub) decide(userCode string, ok bool) bool {
	h.mu.Lock()
	defer h.mu.Unlock()
	for _, p := range h.codes {
		if p.userCode == userCode && !p.used {
			p.approved, p.denied = ok, !ok
			return true
		}
	}
	return false
}

func (h *Hub) token(w http.ResponseWriter, r *http.Request) {
	var in struct {
		DeviceCode string `json:"device_code"`
	}
	_ = json.NewDecoder(r.Body).Decode(&in)
	h.mu.Lock()
	defer h.mu.Unlock()
	p, ok := h.codes[in.DeviceCode]
	switch {
	case !ok || p.used || time.Now().After(p.expires):
		writeJSON(w, 400, map[string]string{"error": "expired_token"})
	case p.denied:
		p.used = true
		writeJSON(w, 400, map[string]string{"error": "access_denied"})
	case !p.approved:
		writeJSON(w, 400, map[string]string{"error": "authorization_pending"})
	default:
		p.used = true
		key := "pld_" + randomString(32)
		id := "dev_" + randomString(9)
		h.keys[key] = id
		writeJSON(w, 200, map[string]any{"device_key": key, "device": map[string]string{"id": id, "name": p.name, "platform": p.platform}})
	}
}

func (h *Hub) device(r *http.Request) (string, bool) {
	key := r.Header.Get("X-Palaia-Device")
	h.mu.Lock()
	defer h.mu.Unlock()
	id, ok := h.keys[key]
	return id, ok && !h.revoked[key]
}

// RevokeAll revokes every device key, as the dashboard would.
func (h *Hub) RevokeAll() {
	h.mu.Lock()
	defer h.mu.Unlock()
	for k := range h.keys {
		h.revoked[k] = true
	}
}

func refuse(w http.ResponseWriter, status int, code, msg string) {
	w.Header().Set("X-Palaia-Gateway", "refused")
	writeJSON(w, status, map[string]string{"error": code, "message": msg})
}

func (h *Hub) signout(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.device(r); !ok {
		refuse(w, 401, "unauthenticated", "Unknown device key.")
		return
	}
	h.mu.Lock()
	h.revoked[r.Header.Get("X-Palaia-Device")] = true
	h.mu.Unlock()
	w.WriteHeader(204)
}

// Active reports whether the hub still accepts this device key.
func (h *Hub) Active(key string) bool {
	h.mu.Lock()
	defer h.mu.Unlock()
	_, known := h.keys[key]
	return known && !h.revoked[key]
}

func (h *Hub) config(w http.ResponseWriter, r *http.Request) {
	id, ok := h.device(r)
	if !ok {
		refuse(w, 401, "unauthenticated", "Unknown device key.")
		return
	}
	creds := []map[string]any{}
	hosts := []string{}
	for _, c := range h.Credentials {
		creds = append(creds, map[string]any{"name": c.Name, "purpose": c.Purpose, "hosts": c.Hosts, "env": c.Env})
		hosts = append(hosts, c.Hosts...)
	}
	writeJSON(w, 200, map[string]any{"device": map[string]string{"id": id, "name": "test"}, "credentials": creds, "intercept_hosts": hosts, "version": "1"})
}

// Forwards returns what was forwarded so far.
func (h *Hub) Forwards() []Forwarded {
	h.mu.Lock()
	defer h.mu.Unlock()
	return append([]Forwarded(nil), h.forwarded...)
}

var hopByHop = []string{"Connection", "Proxy-Connection", "Keep-Alive", "Proxy-Authenticate", "Proxy-Authorization", "Te", "Trailer", "Transfer-Encoding", "Upgrade"}

func (h *Hub) forward(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.device(r); !ok {
		refuse(w, 401, "unauthenticated", "Unknown device key.")
		return
	}
	target, err := url.Parse(r.Header.Get("X-Palaia-Target"))
	if err != nil || target.Scheme != "https" {
		refuse(w, 400, "no_binding", "Bad target.")
		return
	}
	var cred *Credential
	for i := range h.Credentials {
		for _, host := range h.Credentials[i].Hosts {
			if strings.EqualFold(host, target.Hostname()) {
				cred = &h.Credentials[i]
			}
		}
	}
	if cred == nil {
		refuse(w, 403, "no_binding", "No credential is bound to this host.")
		return
	}
	h.mu.Lock()
	h.forwarded = append(h.forwarded, Forwarded{Method: r.Method, Target: target.String(), DeviceKey: r.Header.Get("X-Palaia-Device")})
	h.mu.Unlock()
	out, _ := http.NewRequestWithContext(r.Context(), r.Method, target.String(), r.Body)
	out.Header = r.Header.Clone()
	for k := range out.Header {
		if strings.HasPrefix(strings.ToLower(k), "x-palaia-") {
			out.Header.Del(k)
		}
	}
	for _, k := range hopByHop {
		out.Header.Del(k)
	}
	out.ContentLength = r.ContentLength
	if strings.HasPrefix(out.Header.Get("Authorization"), "Key ") {
		out.Header.Set("Authorization", "Key "+cred.KeyID+":"+cred.Secret)
	}
	if out.Header.Get("hf-api-key") != "" {
		out.Header.Set("hf-api-key", cred.KeyID)
	}
	if out.Header.Get("hf-secret") != "" {
		out.Header.Set("hf-secret", cred.Secret)
	}
	tr := &http.Transport{
		TLSClientConfig:    &tls.Config{RootCAs: h.UpstreamCAs},
		DisableCompression: true,
		DialContext: func(ctx context.Context, network, addr string) (net.Conn, error) {
			host, _, _ := net.SplitHostPort(addr)
			if a, ok := h.UpstreamAddr[strings.ToLower(host)]; ok {
				addr = a
			}
			return (&net.Dialer{}).DialContext(ctx, network, addr)
		},
	}
	defer tr.CloseIdleConnections()
	client := &http.Client{Transport: tr, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	resp, err := client.Do(out)
	if err != nil {
		w.Header().Set("X-Palaia-Gateway", "error")
		writeJSON(w, 502, map[string]string{"error": "upstream_unreachable", "message": fmt.Sprintf("Cannot reach %s.", target.Host)})
		return
	}
	defer resp.Body.Close()
	for _, k := range hopByHop {
		resp.Header.Del(k)
	}
	for k, v := range resp.Header {
		w.Header()[k] = v
	}
	w.WriteHeader(resp.StatusCode)
	// Streamed as it comes, like the hub does.
	if _, err := io.Copy(flushWriter{w}, resp.Body); err != nil {
		// The contract (docs/credential-gateway.md): an answer that breaks
		// off upstream after it started ends without a clean end here too.
		panic(http.ErrAbortHandler)
	}
}

type flushWriter struct{ w http.ResponseWriter }

func (f flushWriter) Write(p []byte) (int, error) {
	n, err := f.w.Write(p)
	if f, ok := f.w.(http.Flusher); ok {
		f.Flush()
	}
	return n, err
}
