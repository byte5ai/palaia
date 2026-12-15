package helper

import (
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/hub"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

const (
	bound   = "api.test.example"
	keyID   = "kid-canary-1"
	secret  = "secret-canary-2"
	unbound = "nobinding.test.example" // in the CA, but the hub has no credential for it
)

type upstream struct {
	mu   sync.Mutex
	reqs []*http.Request
	sums [][32]byte
}

func (u *upstream) last() (*http.Request, [32]byte) {
	u.mu.Lock()
	defer u.mu.Unlock()
	return u.reqs[len(u.reqs)-1], u.sums[len(u.sums)-1]
}

type env struct {
	h      *Helper
	hub    *fakehub.Hub
	up     *upstream
	upSrv  *httptest.Server
	ca     *devca.CA
	notice *bytes.Buffer
}

func setup(t *testing.T) *env {
	// The real service's own certificate authority (stands in for the web PKI).
	t.Setenv(state.DirEnv, t.TempDir())
	svcCA, _, err := devca.LoadOrCreate([]string{bound})
	if err != nil {
		t.Fatal(err)
	}
	svcLeaf, err := svcCA.Leaf(bound)
	if err != nil {
		t.Fatal(err)
	}
	t.Setenv(state.DirEnv, t.TempDir())
	ca, _, err := devca.LoadOrCreate([]string{bound, unbound})
	if err != nil {
		t.Fatal(err)
	}
	// The real service, with a certificate from its own root.
	up := &upstream{}
	upSrv := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		up.mu.Lock()
		up.reqs = append(up.reqs, r)
		up.sums = append(up.sums, sha256.Sum256(body))
		up.mu.Unlock()
		if r.URL.Path == "/truncated" {
			// Half an answer, then the connection breaks.
			io.WriteString(w, "the first half")
			w.(http.Flusher).Flush()
			panic(http.ErrAbortHandler)
		}
		if r.URL.Path == "/redirect" {
			w.Header().Set("Location", "https://elsewhere.example/steal")
			w.WriteHeader(http.StatusFound)
			return
		}
		io.WriteString(w, "upstream says hi "+r.URL.RequestURI())
	}))
	upSrv.TLS = &tls.Config{Certificates: []tls.Certificate{*svcLeaf}}
	upSrv.StartTLS()
	t.Cleanup(upSrv.Close)
	upPool := x509.NewCertPool()
	for _, c := range svcCA.Certs() {
		upPool.AddCert(c)
	}

	fh := fakehub.New()
	t.Cleanup(fh.Close)
	fh.Credentials = []fakehub.Credential{{Name: "t", Hosts: []string{bound}, KeyID: keyID, Secret: secret}}
	fh.UpstreamAddr[bound] = upSrv.Listener.Addr().String()
	fh.UpstreamCAs = upPool

	c, err := hub.New(fh.URL(), "")
	if err != nil {
		t.Fatal(err)
	}
	a, err := c.Authorize(context.Background(), "t", "linux-amd64")
	if err != nil {
		t.Fatal(err)
	}
	fh.Approve(a.UserCode)
	tok, err := c.PollToken(context.Background(), a.DeviceCode)
	if err != nil {
		t.Fatal(err)
	}
	c.Key = tok.DeviceKey

	var notice bytes.Buffer
	h := &Helper{CA: ca, Hub: c, Token: "tok123", Log: log.New(&notice, "", 0)}
	if err := h.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(h.Close)
	return &env{h: h, hub: fh, up: up, upSrv: upSrv, ca: ca, notice: &notice}
}

func (e *env) client(t *testing.T, proxy string, extraRoots ...*x509.Certificate) *http.Client {
	pool := x509.NewCertPool()
	for _, c := range e.ca.Certs() {
		pool.AddCert(c)
	}
	for _, c := range extraRoots {
		pool.AddCert(c)
	}
	pu, err := url.Parse(proxy)
	if err != nil {
		t.Fatal(err)
	}
	tr := &http.Transport{
		Proxy:             http.ProxyURL(pu),
		TLSClientConfig:   &tls.Config{RootCAs: pool},
		ForceAttemptHTTP2: true, // the helper must still answer in HTTP/1.1
	}
	t.Cleanup(tr.CloseIdleConnections)
	return &http.Client{Transport: tr, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
}

func TestInterceptedRequestGoesThroughTheHubWithTheRealValue(t *testing.T) {
	e := setup(t)
	req, _ := http.NewRequest("GET", "https://API.Test.Example/v1/things?q=1&r=two", nil)
	req.Header.Set("Authorization", "Key palaia-t:palaia")
	req.Header.Set("X-Palaia-Device", "pld_spoofed")
	req.Header.Set("X-Palaia-Target", "https://evil.example/")
	resp, err := e.client(t, e.h.URL()).Do(req)
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 200 || string(body) != "upstream says hi /v1/things?q=1&r=two" {
		t.Fatalf("%d %q", resp.StatusCode, body)
	}
	if resp.Proto != "HTTP/1.1" || resp.TLS == nil || resp.TLS.NegotiatedProtocol == "h2" {
		t.Errorf("proto %s alpn %q", resp.Proto, resp.TLS.NegotiatedProtocol)
	}
	got, _ := e.up.last()
	if got.Header.Get("Authorization") != "Key "+keyID+":"+secret {
		t.Errorf("upstream Authorization=%q", got.Header.Get("Authorization"))
	}
	for name := range got.Header {
		if strings.HasPrefix(strings.ToLower(name), "x-palaia") || strings.EqualFold(name, "Proxy-Authorization") {
			t.Errorf("upstream got %s", name)
		}
	}
	fw := e.hub.Forwards()
	if len(fw) != 1 || fw[0].Target != "https://"+bound+"/v1/things?q=1&r=two" || fw[0].DeviceKey != e.h.Hub.Key {
		t.Errorf("forwarded: %+v", fw)
	}
	if strings.Contains(string(body), secret) {
		t.Error("value in the answer")
	}
}

func TestTargetKeepsANonStandardPortAndTheBodyArrivesWhole(t *testing.T) {
	e := setup(t)
	e.hub.UpstreamAddr = map[string]string{bound: e.upSrv.Listener.Addr().String()}
	payload := bytes.Repeat([]byte("0123456789abcdef"), 512*1024) // 8 MiB
	req, _ := http.NewRequest("POST", "https://"+bound+":8443/upload", bytes.NewReader(payload))
	resp, err := e.client(t, e.h.URL()).Do(req)
	if err != nil {
		t.Fatal(err)
	}
	io.Copy(io.Discard, resp.Body)
	resp.Body.Close()
	fw := e.hub.Forwards()
	if len(fw) != 1 || fw[0].Target != "https://"+bound+":8443/upload" {
		t.Fatalf("forwarded: %+v", fw)
	}
	_, sum := e.up.last()
	if sum != sha256.Sum256(payload) {
		t.Error("the body changed on the way")
	}
}

func TestOtherHostsAreTunneledWithoutTheHub(t *testing.T) {
	e := setup(t)
	other := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		io.WriteString(w, "direct "+r.Header.Get("Authorization"))
	}))
	defer other.Close()
	req, _ := http.NewRequest("GET", other.URL+"/blob", nil)
	req.Header.Set("Authorization", "Key palaia-t:palaia")
	resp, err := e.client(t, e.h.URL(), other.Certificate()).Do(req)
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if string(body) != "direct Key palaia-t:palaia" {
		t.Errorf("%q", body)
	}
	// The tunnel shows the server's own certificate, not one from the CA.
	if resp.TLS.PeerCertificates[0].Issuer.String() == e.ca.Certs()[0].Subject.String() {
		t.Error("a host without credential was intercepted")
	}
	if n := len(e.hub.Forwards()); n != 0 {
		t.Errorf("the hub saw %d requests", n)
	}
}

func TestTheHelperServesOnlyWithTheRunToken(t *testing.T) {
	e := setup(t)
	for _, proxy := range []string{
		"http://" + e.h.Addr(),
		"http://palaia:wrong@" + e.h.Addr(),
		"http://other:tok123@" + e.h.Addr(),
	} {
		_, err := e.client(t, proxy).Get("https://" + bound + "/x")
		if err == nil || !strings.Contains(err.Error(), "Proxy Authentication Required") {
			t.Errorf("%s: %v", proxy, err)
		}
	}
	if n := len(e.hub.Forwards()); n != 0 {
		t.Errorf("the hub saw %d requests", n)
	}
	if !strings.HasPrefix(e.h.Addr(), "127.0.0.1:") {
		t.Errorf("listens on %s", e.h.Addr())
	}
}

func TestARefusalReachesTheProgramAndThePerson(t *testing.T) {
	e := setup(t)
	resp, err := e.client(t, e.h.URL()).Get("https://" + unbound + "/x")
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 403 || resp.Header.Get("X-Palaia-Gateway") != "refused" || !strings.Contains(string(body), "no_binding") {
		t.Errorf("%d %v %s", resp.StatusCode, resp.Header, body)
	}
	if !strings.Contains(e.notice.String(), "No credential is bound to this host. [no_binding]") {
		t.Errorf("notice: %q", e.notice.String())
	}
}

// Issue #939: a notice names method, host and path; never the query, which
// may hold a signed URL's signature or a token.
func TestNoticesNeverShowTheQuery(t *testing.T) {
	e := setup(t)
	const secret = "X-Amz-Signature=SIGNED-SECRET-939&token=tok-939"
	resp, err := e.client(t, e.h.URL()).Get("https://" + unbound + "/upload?" + secret)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp, err = e.client(t, e.h.URL()).Get("https://" + bound + "/truncated?" + secret); err == nil {
		_, _ = io.ReadAll(resp.Body)
		resp.Body.Close()
	}
	got := e.notice.String()
	if !strings.Contains(got, "GET https://"+unbound+"/upload: ") || !strings.Contains(got, "/truncated: ") {
		t.Errorf("notices lack method, host and path: %q", got)
	}
	for _, leak := range []string{"SIGNED-SECRET-939", "tok-939", "?"} {
		if strings.Contains(got, leak) {
			t.Errorf("a notice shows %q: %q", leak, got)
		}
	}
}

func TestRedirectsAreReturnedNotFollowed(t *testing.T) {
	e := setup(t)
	resp, err := e.client(t, e.h.URL()).Get("https://" + bound + "/redirect")
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusFound || resp.Header.Get("Location") != "https://elsewhere.example/steal" {
		t.Errorf("%d %v", resp.StatusCode, resp.Header)
	}
	if n := len(e.hub.Forwards()); n != 1 {
		t.Errorf("forwards: %d", n)
	}
}

// B17: when the answer breaks off upstream, the hub aborts its own stream
// without a clean end (docs/credential-gateway.md), and the program must
// see a broken answer too, never a short one that looks complete.
func TestABrokenAnswerReachesTheProgramBroken(t *testing.T) {
	e := setup(t)
	resp, err := e.client(t, e.h.URL()).Get("https://" + bound + "/truncated")
	if err != nil {
		t.Fatal(err)
	}
	body, err := io.ReadAll(resp.Body)
	resp.Body.Close()
	if err == nil {
		t.Fatalf("the program read %q as a complete answer", body)
	}
	if !strings.HasPrefix(string(body), "the first half") {
		t.Errorf("the part that came is lost: %q", body)
	}
	// The helper's connection was closed, so a second request still works.
	resp, err = e.client(t, e.h.URL()).Get("https://" + bound + "/after")
	if err != nil {
		t.Fatal(err)
	}
	body, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	if string(body) != "upstream says hi /after" {
		t.Errorf("next request: %q", body)
	}
}

func TestCleanHeaders(t *testing.T) {
	h := http.Header{}
	h.Set("Connection", "close, X-Custom-Hop")
	h.Set("X-Custom-Hop", "1")
	h.Set("Keep-Alive", "1")
	h.Set("Proxy-Authorization", "Basic x")
	h.Set("X-Palaia-Device", "spoof")
	h.Set("x-palaia-whatever", "1")
	h.Set("Authorization", "Key p")
	CleanHeaders(h, true)
	if len(h) != 1 || h.Get("Authorization") != "Key p" {
		t.Errorf("%v", h)
	}
}

func TestLeavesNameARevocationListTheHelperServes(t *testing.T) {
	e := setup(t)
	resp, err := e.client(t, e.h.URL()).Get("https://" + bound + "/x")
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	leaf := resp.TLS.PeerCertificates[0]
	if len(leaf.CRLDistributionPoints) != 1 || leaf.CRLDistributionPoints[0] != "http://"+e.h.Addr()+devca.CRLPath(0) {
		t.Fatalf("CRL distribution points: %v", leaf.CRLDistributionPoints)
	}
	// Fetched directly, without the proxy password, as Windows does.
	r, err := http.Get(leaf.CRLDistributionPoints[0])
	if err != nil {
		t.Fatal(err)
	}
	der, _ := io.ReadAll(r.Body)
	r.Body.Close()
	crl, err := x509.ParseRevocationList(der)
	if err != nil {
		t.Fatal(err)
	}
	if err := crl.CheckSignatureFrom(e.ca.Certs()[0]); err != nil {
		t.Errorf("CRL not signed by the device CA: %v", err)
	}
	if len(crl.RevokedCertificateEntries) != 0 || !crl.NextUpdate.After(time.Now()) {
		t.Errorf("CRL: %d entries, next update %v", len(crl.RevokedCertificateEntries), crl.NextUpdate)
	}
	// Anything else still needs the password.
	r, err = http.Get("http://" + e.h.Addr() + "/other")
	if err != nil {
		t.Fatal(err)
	}
	r.Body.Close()
	if r.StatusCode != http.StatusProxyAuthRequired {
		t.Errorf("unauthenticated GET /other: %d", r.StatusCode)
	}
}

func TestGatewayMessages(t *testing.T) {
	cases := map[string]string{
		`{"error":"no_value","message":""}`: "the credential has no value yet; enter it in your dashboard [no_value]",
		`{"error":"daily_limit","message":"Today's 100 requests are used up.","dashboard_url":"https://hub/x"}`: "Today's 100 requests are used up. https://hub/x [daily_limit]",
		`not json`:                      "your hub answered 409 (refused)",
		`{"error":"upstream_encoding"}`: "the service answered in an encoding your hub cannot read, so the answer was not passed on [upstream_encoding]",
	}
	for raw, want := range cases {
		if got := GatewayMessage("refused", 409, []byte(raw)); got != want {
			t.Errorf("%s: %q, want %q", raw, got, want)
		}
	}
}
