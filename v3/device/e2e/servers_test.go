//go:build e2e

package e2e

import (
	"crypto/tls"
	"encoding/json"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
)

// seen is one request a test server received.
type seen struct {
	Method, Path, RemoteAddr string
	Header                   http.Header
}

type recorder struct {
	mu   sync.Mutex
	reqs []seen
}

func (r *recorder) add(req *http.Request) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.reqs = append(r.reqs, seen{req.Method, req.URL.RequestURI(), req.RemoteAddr, req.Header.Clone()})
}

func (r *recorder) all() []seen {
	r.mu.Lock()
	defer r.mu.Unlock()
	return append([]seen(nil), r.reqs...)
}

func (r *recorder) count() int { return len(r.all()) }

// apiMarker is in every answer of the fake API.
const apiMarker = "fake-higgsfield-answer-5d1e"

// fakeAPI imitates the few Higgsfield endpoints the SDKs call.
func fakeAPI(t *testing.T, ca *testCA, host string) (*httptest.Server, *recorder) {
	rec := &recorder{}
	mux := http.NewServeMux()
	reply := func(w http.ResponseWriter, v any) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(v)
	}
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		rec.add(r)
		_, _ = io.Copy(io.Discard, r.Body)
		switch {
		case r.Method == "POST" && r.URL.Path == "/e2e/text-to-image":
			reply(w, map[string]string{
				"request_id": "req-1",
				"status_url": "https://" + host + "/requests/req-1/status",
				"cancel_url": "https://" + host + "/requests/req-1/cancel",
			})
		case r.URL.Path == "/e2e/truncated":
			// Half an answer, then the connection breaks.
			w.Header().Set("Content-Type", "application/json")
			_, _ = io.WriteString(w, `{"marker":"`+apiMarker+`","items":[`)
			w.(http.Flusher).Flush()
			panic(http.ErrAbortHandler)
		case strings.HasPrefix(r.URL.Path, "/requests/"):
			reply(w, map[string]string{"status": "completed", "marker": apiMarker})
		default:
			reply(w, []map[string]string{{"id": "m1", "name": apiMarker}})
		}
	})
	return tlsServer(t, mux, ca.leaf(t, host)), rec
}

// plainTLSServer answers every request with body and records it.
func plainTLSServer(t *testing.T, cert tls.Certificate, body string) (*httptest.Server, *recorder) {
	rec := &recorder{}
	h := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		rec.add(r)
		_, _ = io.WriteString(w, body)
	})
	return tlsServer(t, h, cert), rec
}

func tlsServer(t *testing.T, h http.Handler, cert tls.Certificate) *httptest.Server {
	srv := httptest.NewUnstartedServer(h)
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	srv.Listener = ln
	srv.TLS = &tls.Config{Certificates: []tls.Certificate{cert}}
	// Refused handshakes are what some tests expect; keep the log quiet.
	srv.Config.ErrorLog = log.New(io.Discard, "", 0)
	srv.StartTLS()
	t.Cleanup(srv.Close)
	return srv
}

func port(srv *httptest.Server) string {
	_, p, _ := net.SplitHostPort(srv.Listener.Addr().String())
	return p
}
