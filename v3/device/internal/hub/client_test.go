package hub

import (
	"context"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestNormalizeURL(t *testing.T) {
	ok := map[string]string{
		"https://palaia.example.com/":     "https://palaia.example.com",
		"palaia.example.com":              "https://palaia.example.com",
		"http://127.0.0.1:8080":           "http://127.0.0.1:8080",
		"http://localhost:8080/":          "http://localhost:8080",
		"http://192.168.1.20:8080":        "http://192.168.1.20:8080",
		"http://100.101.102.103":          "http://100.101.102.103",
		"https://example.com/palaia-hub/": "https://example.com/palaia-hub",
	}
	for in, want := range ok {
		got, err := NormalizeURL(in)
		if err != nil || got != want {
			t.Errorf("%s → %q, %v; want %q", in, got, err, want)
		}
	}
	for _, bad := range []string{"", "http://8.8.8.8", "ftp://example.com", "https://user:pw@example.com", "https://example.com/?x=1"} {
		if got, err := NormalizeURL(bad); err == nil {
			t.Errorf("%q accepted as %q", bad, got)
		}
	}
}

// recorder is a plain HTTP server that remembers the device keys it saw.
type recorder struct {
	*httptest.Server
	mu   sync.Mutex
	keys []string
}

func newRecorder(t *testing.T) *recorder {
	r := &recorder{}
	r.Server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		r.mu.Lock()
		r.keys = append(r.keys, req.Header.Get(DeviceHeader))
		r.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		io.WriteString(w, `{"version":"1"}`)
	}))
	t.Cleanup(r.Close)
	return r
}

func (r *recorder) seen() []string {
	r.mu.Lock()
	defer r.mu.Unlock()
	return append([]string(nil), r.keys...)
}

func portOf(t *testing.T, s *httptest.Server) string {
	_, p, err := net.SplitHostPort(s.Listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	return p
}

// B14: a name that was private when palaia checked it and public when the
// connection is made (DNS rebinding, or simply a changed record) must not
// get the device key over plain http.
func TestAPlainHTTPHubIsReachedOnlyAtAnAddressCheckedPrivate(t *testing.T) {
	hubSrv := newRecorder(t)
	useFakeDNS(t, map[string][]string{"hub.lan": {"127.0.0.1", "203.0.113.7"}})
	c, err := New("http://hub.lan:"+portOf(t, hubSrv.Server), "pld_canary")
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_, err = c.Config(ctx)
	if err == nil || !strings.Contains(err.Error(), "203.0.113.7") || !strings.Contains(err.Error(), "not a private address") {
		t.Fatalf("want a refusal naming the public address, got %v", err)
	}
	if n := len(hubSrv.seen()); n != 0 {
		t.Errorf("the hub saw %d requests", n)
	}
}

func TestAPlainHTTPHubIsReachedAtTheCheckedAddress(t *testing.T) {
	hubSrv := newRecorder(t)
	useFakeDNS(t, map[string][]string{"hub.lan": {"127.0.0.1"}})
	c, err := New("http://hub.lan:"+portOf(t, hubSrv.Server), "pld_canary")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := c.Config(context.Background()); err != nil {
		t.Fatal(err)
	}
	if got := hubSrv.seen(); len(got) != 1 || got[0] != "pld_canary" {
		t.Errorf("the hub saw %v", got)
	}
}

// B14: an HTTP proxy from the environment (HTTP_PROXY) is outside the
// private network palaia checked; over plain http it would read the device
// key. Go reads the proxy variables once per process, so the request runs
// in a child process with HTTP_PROXY set.
func TestAPlainHTTPHubIsNeverReachedThroughAProxy(t *testing.T) {
	if os.Getenv("PALAIA_TEST_PROXY_CHILD") != "" {
		return
	}
	hubSrv, proxy := newRecorder(t), newRecorder(t)
	cmd := exec.Command(os.Args[0], "-test.run=^TestProxyChild$", "-test.count=1")
	cmd.Env = append(os.Environ(),
		"PALAIA_TEST_PROXY_CHILD=http://hub.lan:"+portOf(t, hubSrv.Server),
		"HTTP_PROXY="+proxy.URL, "http_proxy="+proxy.URL, "NO_PROXY=", "no_proxy=")
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("child: %v\n%s", err, out)
	}
	if got := proxy.seen(); len(got) != 0 {
		t.Errorf("the proxy saw the device key: %v", got)
	}
	if got := hubSrv.seen(); len(got) != 1 || got[0] != "pld_canary" {
		t.Errorf("the hub saw %v\n%s", got, out)
	}
}

func TestProxyChild(t *testing.T) {
	hubURL := os.Getenv("PALAIA_TEST_PROXY_CHILD")
	if hubURL == "" {
		t.Skip("runs only as the child of TestAPlainHTTPHubIsNeverReachedThroughAProxy")
	}
	useFakeDNS(t, map[string][]string{"hub.lan": {"127.0.0.1"}})
	c, err := New(hubURL, "pld_canary")
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_, err = c.Config(ctx)
	t.Logf("config: %v", err)
}

func TestAnswersOverTheLimitAreNamed(t *testing.T) {
	size := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, `{"text": "`+strings.Repeat("x", size)+`"}`)
	}))
	defer srv.Close()
	c, err := New(srv.URL, "pld_x")
	if err != nil {
		t.Fatal(err)
	}
	size = maxAnswer
	if _, err := c.AgentsBriefing(t.Context(), &AgentsBriefingRequest{}); err == nil || !strings.Contains(err.Error(), "more than 1 MiB") {
		t.Errorf("briefing: %v", err)
	}
	if _, err := c.AgentsSync(t.Context(), &AgentsSyncRequest{}); err != nil {
		t.Errorf("sync within its limit: %v", err)
	}
	size = syncBase
	if _, err := c.AgentsSync(t.Context(), &AgentsSyncRequest{}); err == nil || !strings.Contains(err.Error(), "more than 8 MiB") {
		t.Errorf("sync: %v", err)
	}
}
