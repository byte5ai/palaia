// Package helper is the local proxy `palaia run` starts for its child. It
// listens on 127.0.0.1 only, on a random port, and only while the child
// runs. CONNECT to a host with a credential is answered with TLS under a
// certificate from the device CA (HTTP/1.1 only), and every request on it
// is sent to the hub's /gateway/v1/forward, which puts the credential in.
// CONNECT to any other host becomes a plain tunnel the helper never looks
// into.
package helper

import (
	"bufio"
	"bytes"
	"context"
	"crypto/subtle"
	"crypto/tls"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/devca"
	"github.com/byte5ai/palaia/v3/device/internal/hub"
)

// ProxyUser is the user name in the proxy URL; the password is a random
// per-run token, so other users of the machine cannot use the helper.
const ProxyUser = "palaia"

// Helper is a running proxy.
type Helper struct {
	CA      *devca.CA
	Hub     *hub.Client
	Token   string
	Log     *log.Logger // one-line notices for the person (refusals); never values
	Dial    func(ctx context.Context, network, addr string) (net.Conn, error)
	ln      net.Listener
	inner   *http.Server
	conns   chan net.Conn
	wg      sync.WaitGroup
	closeMu sync.Mutex
	closed  bool
}

// Start listens on 127.0.0.1:0.
func (h *Helper) Start() error {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return fmt.Errorf("cannot start the local helper: %w", err)
	}
	h.ln = ln
	h.CA.CRLBase = "http://" + ln.Addr().String()
	if h.Dial == nil {
		d := &net.Dialer{Timeout: 30 * time.Second, KeepAlive: 30 * time.Second}
		h.Dial = d.DialContext
	}
	h.conns = make(chan net.Conn)
	h.inner = &http.Server{
		Handler:           http.HandlerFunc(h.forward),
		ReadHeaderTimeout: 2 * time.Minute,
		IdleTimeout:       5 * time.Minute,
		ErrorLog:          log.New(io.Discard, "", 0),
		ConnContext: func(ctx context.Context, c net.Conn) context.Context {
			if t, ok := c.(*targetConn); ok {
				return context.WithValue(ctx, targetKey{}, t.authority)
			}
			return ctx
		},
	}
	go func() { _ = h.inner.Serve(&chanListener{ch: h.conns, addr: ln.Addr(), done: make(chan struct{})}) }()
	outer := &http.Server{
		Handler:           http.HandlerFunc(h.serveProxy),
		ReadHeaderTimeout: 30 * time.Second,
		ErrorLog:          log.New(io.Discard, "", 0),
	}
	go func() { _ = outer.Serve(ln) }()
	return nil
}

// URL is the proxy URL for HTTPS_PROXY, with the run token as password.
func (h *Helper) URL() string {
	return (&url.URL{Scheme: "http", User: url.UserPassword(ProxyUser, h.Token), Host: h.ln.Addr().String()}).String()
}

// Addr is the listening address.
func (h *Helper) Addr() string { return h.ln.Addr().String() }

// Close stops listening. Running tunnels end with the process.
func (h *Helper) Close() {
	h.closeMu.Lock()
	defer h.closeMu.Unlock()
	if h.closed {
		return
	}
	h.closed = true
	_ = h.ln.Close()
	_ = h.inner.Close()
}

func (h *Helper) authorized(r *http.Request) bool {
	v := r.Header.Get("Proxy-Authorization")
	scheme, cred, ok := strings.Cut(v, " ")
	if !ok || !strings.EqualFold(scheme, "Basic") {
		return false
	}
	raw, err := base64.StdEncoding.DecodeString(strings.TrimSpace(cred))
	if err != nil {
		return false
	}
	user, pass, ok := strings.Cut(string(raw), ":")
	return ok && user == ProxyUser && subtle.ConstantTimeCompare([]byte(pass), []byte(h.Token)) == 1
}

func (h *Helper) serveProxy(w http.ResponseWriter, r *http.Request) {
	// The device CA's (empty) revocation lists (devca.CRLPath). They are
	// public data, so they need no proxy password.
	if r.Method == http.MethodGet && !r.URL.IsAbs() {
		if crl, ok, err := h.CA.CRL(r.URL.Path, time.Now()); ok {
			if err != nil {
				http.Error(w, "no CRL", http.StatusInternalServerError)
				return
			}
			w.Header().Set("Content-Type", "application/pkix-crl")
			_, _ = w.Write(crl)
			return
		}
	}
	if !h.authorized(r) {
		w.Header().Set("Proxy-Authenticate", `Basic realm="palaia"`)
		http.Error(w, "palaia: this helper serves only the program started by `palaia run`", http.StatusProxyAuthRequired)
		return
	}
	if r.Method != http.MethodConnect {
		// Only HTTPS goes through the helper (HTTPS_PROXY); a plain http://
		// request never carries a credential.
		http.Error(w, "palaia: the helper only handles https:// requests", http.StatusMethodNotAllowed)
		return
	}
	host, port, err := net.SplitHostPort(r.Host)
	if err != nil {
		host, port = r.Host, "443"
	}
	// One spelling of the host from here on (the hub matches bindings on it).
	host = strings.TrimSuffix(strings.ToLower(host), ".")
	if h.CA.Covers(host) {
		h.intercept(w, host, port)
		return
	}
	h.tunnel(w, r.Context(), net.JoinHostPort(host, port))
}

func hijack(w http.ResponseWriter) (net.Conn, *bufio.ReadWriter, error) {
	hj, ok := w.(http.Hijacker)
	if !ok {
		return nil, nil, errors.New("cannot take over the connection")
	}
	return hj.Hijack()
}

func (h *Helper) tunnel(w http.ResponseWriter, ctx context.Context, addr string) {
	ctx, cancel := context.WithTimeout(ctx, 30*time.Second)
	up, err := h.Dial(ctx, "tcp", addr)
	cancel()
	if err != nil {
		http.Error(w, "palaia: cannot reach "+addr, http.StatusBadGateway)
		return
	}
	client, rw, err := hijack(w)
	if err != nil {
		_ = up.Close()
		return
	}
	if _, err := io.WriteString(client, "HTTP/1.1 200 Connection established\r\n\r\n"); err != nil {
		_ = up.Close()
		_ = client.Close()
		return
	}
	// Bytes the client sent right after CONNECT may sit in the buffer.
	if n := rw.Reader.Buffered(); n > 0 {
		buf, _ := rw.Reader.Peek(n)
		if _, err := up.Write(buf); err != nil {
			_ = up.Close()
			_ = client.Close()
			return
		}
	}
	go pipe(up, client)
	pipe(client, up)
}

func pipe(dst, src net.Conn) {
	_, _ = io.Copy(dst, src)
	if tc, ok := dst.(interface{ CloseWrite() error }); ok {
		_ = tc.CloseWrite()
	} else {
		_ = dst.Close()
	}
	_ = src.Close()
}

func (h *Helper) intercept(w http.ResponseWriter, host, port string) {
	client, rw, err := hijack(w)
	if err != nil {
		return
	}
	if _, err := io.WriteString(client, "HTTP/1.1 200 Connection established\r\n\r\n"); err != nil {
		_ = client.Close()
		return
	}
	raw := net.Conn(client)
	if n := rw.Reader.Buffered(); n > 0 {
		buf, _ := rw.Reader.Peek(n)
		raw = &prefixConn{Conn: client, prefix: append([]byte(nil), buf...)}
	}
	cert, err := h.CA.Leaf(host)
	if err != nil {
		_ = client.Close()
		return
	}
	tlsConn := tls.Server(raw, &tls.Config{
		Certificates: []tls.Certificate{*cert},
		NextProtos:   []string{"http/1.1"},
		MinVersion:   tls.VersionTLS12,
	})
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	err = tlsConn.HandshakeContext(ctx)
	cancel()
	if err != nil {
		_ = tlsConn.Close()
		return
	}
	authority := host
	if port != "443" {
		authority = net.JoinHostPort(host, port)
	}
	h.closeMu.Lock()
	closed := h.closed
	h.closeMu.Unlock()
	if closed {
		_ = tlsConn.Close()
		return
	}
	h.conns <- &targetConn{Conn: tlsConn, authority: authority}
}

type targetKey struct{}

type targetConn struct {
	net.Conn
	authority string
}

type prefixConn struct {
	net.Conn
	prefix []byte
}

func (c *prefixConn) Read(p []byte) (int, error) {
	if len(c.prefix) > 0 {
		n := copy(p, c.prefix)
		c.prefix = c.prefix[n:]
		return n, nil
	}
	return c.Conn.Read(p)
}

type chanListener struct {
	ch   chan net.Conn
	addr net.Addr
	once sync.Once
	done chan struct{}
}

func (l *chanListener) Accept() (net.Conn, error) {
	select {
	case c := <-l.ch:
		return c, nil
	case <-l.done:
		return nil, net.ErrClosed
	}
}

func (l *chanListener) Close() error {
	l.once.Do(func() { close(l.done) })
	return nil
}

func (l *chanListener) Addr() net.Addr { return l.addr }

// hopByHop are the headers that belong to one connection (RFC 9110 7.6.1).
var hopByHop = []string{
	"Connection", "Proxy-Connection", "Keep-Alive", "Proxy-Authenticate",
	"Proxy-Authorization", "Te", "Trailer", "Transfer-Encoding", "Upgrade",
}

// CleanHeaders removes hop-by-hop headers, the ones Connection names, and
// for requests every X-Palaia-* header, so a program cannot speak for the
// device or pick the target itself.
func CleanHeaders(h http.Header, dropPalaia bool) {
	for _, f := range h.Values("Connection") {
		for _, name := range strings.Split(f, ",") {
			if name = strings.TrimSpace(name); name != "" {
				h.Del(name)
			}
		}
	}
	for _, name := range hopByHop {
		h.Del(name)
	}
	if dropPalaia {
		for name := range h {
			if strings.HasPrefix(strings.ToLower(name), "x-palaia-") {
				delete(h, name)
			}
		}
	}
}

func (h *Helper) forward(w http.ResponseWriter, r *http.Request) {
	authority, _ := r.Context().Value(targetKey{}).(string)
	if authority == "" {
		http.Error(w, "palaia: no target", http.StatusBadGateway)
		return
	}
	// The target host is the one the program connected to; a Host header
	// naming something else does not move the request elsewhere.
	target := "https://" + authority + r.URL.RequestURI()
	// What a notice names: host and path, never the query, which may hold a
	// signed URL's signature or a token (issue #939).
	shown := "https://" + authority + r.URL.EscapedPath()
	out, err := http.NewRequestWithContext(r.Context(), r.Method, h.Hub.ForwardURL(), r.Body)
	if err != nil {
		http.Error(w, "palaia: bad request", http.StatusBadRequest)
		return
	}
	out.Header = r.Header.Clone()
	CleanHeaders(out.Header, true)
	out.Header.Set(hub.DeviceHeader, h.Hub.Key)
	out.Header.Set(hub.TargetHeader, target)
	out.ContentLength = r.ContentLength
	if r.ContentLength == 0 {
		out.Body = http.NoBody
	}
	resp, err := h.Hub.HTTP.Do(out)
	if err != nil {
		h.notice("palaia: cannot reach the hub for %s %s: %v", r.Method, shown, err)
		w.Header().Set(hub.GatewayHeader, "error")
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusBadGateway)
		_, _ = io.WriteString(w, `{"error":"hub_unreachable","message":"palaia cannot reach your hub right now."}`)
		return
	}
	defer resp.Body.Close()
	var body io.Reader = resp.Body
	if g := resp.Header.Get(hub.GatewayHeader); g != "" {
		// The hub's own answer (refused / error): small JSON. Read it to tell
		// the person why, then pass the same bytes on to the program.
		raw, _ := io.ReadAll(io.LimitReader(resp.Body, 64<<10))
		h.notice("palaia: %s %s: %s", r.Method, shown, GatewayMessage(g, resp.StatusCode, raw))
		body = io.MultiReader(bytes.NewReader(raw), resp.Body)
	}
	CleanHeaders(resp.Header, false)
	for k, v := range resp.Header {
		w.Header()[k] = v
	}
	if resp.ContentLength >= 0 && resp.Header.Get("Content-Length") == "" {
		w.Header().Set("Content-Length", fmt.Sprint(resp.ContentLength))
	}
	w.WriteHeader(resp.StatusCode)
	flusher, _ := w.(http.Flusher)
	buf := make([]byte, 32*1024)
	for {
		n, rerr := body.Read(buf)
		if n > 0 {
			if _, werr := w.Write(buf[:n]); werr != nil {
				return
			}
			if flusher != nil {
				flusher.Flush()
			}
		}
		if rerr == io.EOF {
			return
		}
		if rerr != nil {
			// The hub's answer broke off (the hub aborts its stream when the
			// service's answer breaks, docs/credential-gateway.md). Pass it
			// on as broken: close the program's connection without a clean
			// end, so it never takes a partial body for a whole one.
			h.notice("palaia: %s %s: the answer broke off: %v", r.Method, shown, rerr)
			panic(http.ErrAbortHandler)
		}
	}
}

func (h *Helper) notice(format string, args ...any) {
	if h.Log != nil {
		h.Log.Printf(format, args...)
	}
}

// fallbackMessages say what each gateway code means when the hub's answer
// carries no message (codes: v3/docs/credential-gateway.md).
var fallbackMessages = map[string]string{
	"unauthenticated":      "your hub does not accept this device's key any more; run `palaia signin`",
	"not_granted":          "this device may not use the credential for this address; choose the device on the credential in your dashboard",
	"no_binding":           "no credential may be sent to this address",
	"ambiguous":            "several credentials fit this address; give them their own paths in your dashboard",
	"rule_blocked":         "a rule on the credential blocks this request",
	"daily_limit":          "today's requests under the credential's limit are used up",
	"paused":               "the credential is paused in your dashboard",
	"no_value":             "the credential has no value yet; enter it in your dashboard",
	"too_large":            "the request is larger than the credential's size limit",
	"upstream_unreachable": "your hub could not reach the service",
	"upstream_tls":         "the service's certificate was not valid, so your hub sent nothing",
	"upstream_encoding":    "the service answered in an encoding your hub cannot read, so the answer was not passed on",
}

// GatewayMessage turns a refusal or error the hub wrote itself into one
// plain line for the person running the program.
func GatewayMessage(kind string, status int, raw []byte) string {
	var e struct {
		Error        string `json:"error"`
		Message      string `json:"message"`
		DashboardURL string `json:"dashboard_url"`
	}
	_ = json.Unmarshal(raw, &e)
	msg := strings.TrimSpace(e.Message)
	if msg == "" {
		msg = fallbackMessages[e.Error]
	}
	if msg == "" {
		msg = fmt.Sprintf("your hub answered %d (%s)", status, kind)
	}
	if e.DashboardURL != "" {
		msg += " " + e.DashboardURL
	}
	if e.Error != "" {
		msg += " [" + e.Error + "]"
	}
	return msg
}
