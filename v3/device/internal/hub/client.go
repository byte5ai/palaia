// Package hub talks to the palaia hub's device endpoints under /gateway/v1/.
package hub

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// DeviceHeader carries the device key on every device request. It is not
// Authorization, which belongs to the forwarded request.
const DeviceHeader = "X-Palaia-Device"

// TargetHeader names the upstream URL of a forwarded request.
const TargetHeader = "X-Palaia-Target"

// GatewayHeader marks an answer the gateway wrote itself (refused / error).
const GatewayHeader = "X-Palaia-Gateway"

// Client is a hub connection.
type Client struct {
	Base string // e.g. https://palaia.example.com (no trailing slash)
	Key  string // the device key, empty before sign-in
	HTTP *http.Client
}

// New checks the hub URL and returns a client for it.
func New(rawURL, key string) (*Client, error) {
	base, err := NormalizeURL(rawURL)
	if err != nil {
		return nil, err
	}
	return &Client{Base: base, Key: key, HTTP: newHTTPClient(strings.HasPrefix(base, "http://"))}, nil
}

func newHTTPClient(plain bool) *http.Client {
	t := http.DefaultTransport.(*http.Transport).Clone()
	t.ResponseHeaderTimeout = 0 // forwarded calls may take long; the caller's context bounds them
	// Pass bodies through exactly as they are: no added Accept-Encoding,
	// no transparent decompression of a forwarded response.
	t.DisableCompression = true
	if plain {
		// Plain http carries the device key in clear text, so it goes only
		// to an address inside the private network: never through a proxy
		// (one from HTTP_PROXY sits outside what palaia checked), and only
		// to an address checked private at the moment of connecting (a
		// name resolved once for the check and again by the dialer could
		// meanwhile point elsewhere).
		t.Proxy = nil
		t.DialContext = dialPrivate
	}
	return &http.Client{
		Transport: t,
		// Redirects are never followed: a forwarded request's redirect
		// belongs to the program, and the device key must not travel on.
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
}

// NormalizeURL accepts https:// anywhere and http:// only for a hub on this
// machine or in a private network (LAN, tailnet), like the hub's own /mcp.
func NormalizeURL(raw string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return "", errors.New("no hub address given; use --hub https://your-palaia-address")
	}
	if !strings.Contains(raw, "://") {
		raw = "https://" + raw
	}
	u, err := url.Parse(raw)
	if err != nil || u.Host == "" {
		return "", fmt.Errorf("%q is not a hub address", raw)
	}
	if u.User != nil || u.RawQuery != "" || u.Fragment != "" {
		return "", fmt.Errorf("%q is not a plain hub address", raw)
	}
	switch u.Scheme {
	case "https":
	case "http":
		if !privateHost(u.Hostname()) {
			return "", fmt.Errorf("%s uses plain http on a public address; palaia only signs in over https there", raw)
		}
	default:
		return "", fmt.Errorf("%q is not an http or https address", raw)
	}
	return strings.TrimRight(u.Scheme+"://"+u.Host+u.Path, "/"), nil
}

var privateNets = func() []*net.IPNet {
	var out []*net.IPNet
	for _, c := range []string{"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "fc00::/7", "fe80::/10"} {
		_, n, _ := net.ParseCIDR(c)
		out = append(out, n)
	}
	return out
}()

func privateIP(ip net.IP) bool {
	if ip.IsLoopback() {
		return true
	}
	for _, n := range privateNets {
		if n.Contains(ip) {
			return true
		}
	}
	return false
}

// privateHost is true when every address the name has is loopback or
// private (RFC 1918, CGNAT/tailnet, link-local, ULA). It gives an early,
// clear answer at sign-in; dialPrivate checks again on every connection.
func privateHost(host string) bool {
	if ip := net.ParseIP(host); ip != nil {
		return privateIP(ip)
	}
	if host == "localhost" {
		return true
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	addrs, err := net.DefaultResolver.LookupIPAddr(ctx, host)
	if err != nil || len(addrs) == 0 {
		return false
	}
	for _, a := range addrs {
		if !privateIP(a.IP) {
			return false
		}
	}
	return true
}

// dialPrivate resolves the hub's name, refuses unless every address is
// loopback or private, and connects to exactly those checked addresses.
func dialPrivate(ctx context.Context, network, addr string) (net.Conn, error) {
	host, port, err := net.SplitHostPort(addr)
	if err != nil {
		return nil, err
	}
	var ips []net.IP
	if ip := net.ParseIP(host); ip != nil {
		ips = []net.IP{ip}
	} else {
		addrs, err := net.DefaultResolver.LookupIPAddr(ctx, host)
		if err != nil {
			return nil, err
		}
		for _, a := range addrs {
			ips = append(ips, a.IP)
		}
	}
	if len(ips) == 0 {
		return nil, fmt.Errorf("%s has no address", host)
	}
	for _, ip := range ips {
		if !privateIP(ip) {
			return nil, fmt.Errorf("%s now points to %s, which is not a private address; palaia sends the device key over plain http only inside a private network (use https)", host, ip)
		}
	}
	d := &net.Dialer{Timeout: 30 * time.Second, KeepAlive: 30 * time.Second}
	var errs []error
	for _, ip := range ips {
		c, err := d.DialContext(ctx, network, net.JoinHostPort(ip.String(), port))
		if err == nil {
			return c, nil
		}
		errs = append(errs, err)
	}
	return nil, errors.Join(errs...)
}

// APIError is a non-success answer of the hub.
type APIError struct {
	Status       int
	Code         string `json:"error"`
	Message      string `json:"message"`
	DashboardURL string `json:"dashboard_url"`
}

func (e *APIError) Error() string {
	msg := e.Message
	if msg == "" {
		msg = e.Code
	}
	if msg == "" {
		msg = http.StatusText(e.Status)
	}
	if e.DashboardURL != "" {
		msg += " (" + e.DashboardURL + ")"
	}
	return fmt.Sprintf("the hub answered %d: %s", e.Status, msg)
}

// maxAnswer is the longest answer palaia reads, except for a sync.
const maxAnswer = 1 << 20

func (c *Client) do(ctx context.Context, method, path string, in, out any) error {
	return c.doLimit(ctx, method, path, in, out, maxAnswer)
}

// doLimit is do for an answer of at most limit bytes; a longer one is an
// error that says so, never a cut-off text.
func (c *Client) doLimit(ctx context.Context, method, path string, in, out any, limit int64) error {
	var body io.Reader
	if in != nil {
		raw, err := json.Marshal(in)
		if err != nil {
			return err
		}
		body = bytes.NewReader(raw)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.Base+path, body)
	if err != nil {
		return err
	}
	req.Header.Set("Accept", "application/json")
	if in != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if c.Key != "" {
		req.Header.Set(DeviceHeader, c.Key)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return fmt.Errorf("cannot reach the hub at %s: %w", c.Base, err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		return err
	}
	tooLong := int64(len(raw)) > limit
	if resp.StatusCode/100 != 2 {
		e := &APIError{Status: resp.StatusCode}
		_ = json.Unmarshal(raw, e)
		e.Status = resp.StatusCode
		return e
	}
	if tooLong {
		return fmt.Errorf("the hub at %s sent an answer of more than %d MiB, the most palaia reads here, so it was not used", c.Base, limit>>20)
	}
	if out != nil && len(raw) > 0 {
		if err := json.Unmarshal(raw, out); err != nil {
			return fmt.Errorf("the hub at %s sent an answer palaia cannot read: %w", c.Base, err)
		}
	}
	return nil
}

// Authorization is the start of a device sign-in (RFC 8628 shape).
type Authorization struct {
	DeviceCode              string `json:"device_code"`
	UserCode                string `json:"user_code"`
	VerificationURI         string `json:"verification_uri"`
	VerificationURIComplete string `json:"verification_uri_complete"`
	ExpiresIn               int    `json:"expires_in"`
	Interval                int    `json:"interval"`
	// Message, sent when the hub knows no trusted address for the
	// dashboard (both links are then empty): where to confirm the code.
	Message string `json:"message"`
}

// Authorize starts a sign-in.
func (c *Client) Authorize(ctx context.Context, name, platform string) (*Authorization, error) {
	var a Authorization
	err := c.do(ctx, http.MethodPost, "/gateway/v1/device/authorize", map[string]string{"name": name, "platform": platform}, &a)
	if err != nil {
		return nil, err
	}
	if a.DeviceCode == "" || a.UserCode == "" {
		return nil, errors.New("the hub did not start a sign-in")
	}
	return &a, nil
}

// DeviceInfo identifies this device on the hub.
type DeviceInfo struct {
	ID       string `json:"id"`
	Name     string `json:"name"`
	Platform string `json:"platform"`
}

// Token is a finished sign-in.
type Token struct {
	DeviceKey string     `json:"device_key"`
	Device    DeviceInfo `json:"device"`
}

// PollToken asks once whether the sign-in was approved. It returns the
// RFC 8628 error code ("authorization_pending", "slow_down", …) as an
// *APIError with that Code.
func (c *Client) PollToken(ctx context.Context, deviceCode string) (*Token, error) {
	var t Token
	if err := c.do(ctx, http.MethodPost, "/gateway/v1/device/token", map[string]string{"device_code": deviceCode}, &t); err != nil {
		return nil, err
	}
	if !strings.HasPrefix(t.DeviceKey, "pld_") {
		return nil, errors.New("the hub sent no device key")
	}
	return &t, nil
}

// SignOut revokes this device's key on the hub.
func (c *Client) SignOut(ctx context.Context) error {
	return c.do(ctx, http.MethodPost, "/gateway/v1/device/signout", nil, nil)
}

// Credential is one credential granted to this device; never a value.
type Credential struct {
	Name    string            `json:"name"`
	Purpose string            `json:"purpose"`
	Hosts   []string          `json:"hosts"`
	Env     map[string]string `json:"env"`
}

// Config is what a device may use.
type Config struct {
	Device         DeviceInfo   `json:"device"`
	Credentials    []Credential `json:"credentials"`
	InterceptHosts []string     `json:"intercept_hosts"`
	Version        string       `json:"version"`
}

// Config fetches this device's credentials and intercepted hosts.
func (c *Client) Config(ctx context.Context) (*Config, error) {
	var cfg Config
	if err := c.do(ctx, http.MethodGet, "/gateway/v1/config", nil, &cfg); err != nil {
		return nil, err
	}
	return &cfg, nil
}

// ForwardURL is where forwarded requests go.
func (c *Client) ForwardURL() string { return c.Base + "/gateway/v1/forward" }

// Agent rules (SPEC-710). The hub sends content and hook definitions; the
// device decides itself which files they go into, and runs a hook command
// only after a person approved that exact version on this computer.

// AgentsProject is the palaia project a repo belongs to.
type AgentsProject struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

// AgentsBriefingRequest asks for the session-start briefing of one app in
// one working folder.
type AgentsBriefingRequest struct {
	App     string   `json:"app"`
	Cwd     string   `json:"cwd,omitempty"`
	Remotes []string `json:"remotes"`
}

// AgentsBriefing is the briefing text; empty when no rule applies.
type AgentsBriefing struct {
	Text     string         `json:"text"`
	Chars    int            `json:"chars"`
	Revision int64          `json:"revision"`
	Project  *AgentsProject `json:"project"`
}

// AgentsBriefing fetches the briefing for a session start.
func (c *Client) AgentsBriefing(ctx context.Context, req *AgentsBriefingRequest) (*AgentsBriefing, error) {
	if req.Remotes == nil {
		req.Remotes = []string{}
	}
	var b AgentsBriefing
	if err := c.do(ctx, http.MethodPost, "/gateway/v1/agents/briefing", req, &b); err != nil {
		return nil, err
	}
	return &b, nil
}

// AgentsApp is how one app gets palaia's rules on this computer.
type AgentsApp struct {
	App   string `json:"app"`
	Mode  string `json:"mode"` // "hook" or "file"
	Files bool   `json:"files"`
}

// AgentsSlotRequest names one of the device's own file slots, the apps
// that read it, and which parts of palaia's block it takes: the rules (some
// reading app is in file mode) and the agent text (some reading app wants
// it in the file).
type AgentsSlotRequest struct {
	Slot         string   `json:"slot"`
	Apps         []string `json:"apps"`
	IncludeRules bool     `json:"include_rules"`
	IncludeText  bool     `json:"include_text"`
}

// AgentsRepoRequest is one repo registered on this computer.
type AgentsRepoRequest struct {
	Repo    string              `json:"repo"`
	Path    string              `json:"path"`
	Remotes []string            `json:"remotes"`
	Slots   []AgentsSlotRequest `json:"slots"`
}

// AgentsSyncRequest says what this computer serves.
type AgentsSyncRequest struct {
	Revision  *int64              `json:"revision"`
	Apps      []AgentsApp         `json:"apps"`
	UserSlots []AgentsSlotRequest `json:"user_slots"`
	Repos     []AgentsRepoRequest `json:"repos"`
}

// AgentsSlot is palaia's block content for one slot; nil means palaia has
// nothing for it.
type AgentsSlot struct {
	Slot    string  `json:"slot"`
	Content *string `json:"content"`
}

// AgentsRepo is the content for one registered repo.
type AgentsRepo struct {
	Repo    string         `json:"repo"`
	Project *AgentsProject `json:"project"`
	Slots   []AgentsSlot   `json:"slots"`
}

// AgentsHook is one of the owner's hooks as the hub has it now.
type AgentsHook struct {
	ID       string   `json:"id"`
	Name     string   `json:"name"`
	Event    string   `json:"event"`
	Matcher  string   `json:"matcher"`
	Command  string   `json:"command"`
	TimeoutS int      `json:"timeout_s"`
	Apps     []string `json:"apps"`
	Version  int      `json:"version"`
	SHA      string   `json:"sha"`
}

// AgentsSync is the hub's answer to a sync.
type AgentsSync struct {
	Revision  int64        `json:"revision"`
	Stopped   bool         `json:"stopped"`
	UserSlots []AgentsSlot `json:"user_slots"`
	Repos     []AgentsRepo `json:"repos"`
	Hooks     []AgentsHook `json:"hooks"`
}

// What the hub's own limits (SPEC-710) let a sync answer grow to: an agent
// text of 8,000 characters per slot, and rules of 9,000 characters per app
// that reads it, twice that with the labels naming their apps. A character
// takes up to 12 bytes as escaped JSON. The rest is for the hooks.
const (
	syncBase         = 8 << 20
	syncTextPerSlot  = 12 * 8000
	syncRulesPerApp  = 12 * 2 * 9000
	syncSlotEnvelope = 1024
)

// syncAnswerLimit is the longest answer to req.
func syncAnswerLimit(req *AgentsSyncRequest) int64 {
	limit := int64(syncBase)
	add := func(slots []AgentsSlotRequest) {
		for _, s := range slots {
			limit += syncSlotEnvelope + syncTextPerSlot
			if s.IncludeRules {
				limit += int64(len(s.Apps)) * syncRulesPerApp
			}
		}
	}
	add(req.UserSlots)
	for _, r := range req.Repos {
		limit += syncSlotEnvelope
		add(r.Slots)
	}
	return limit
}

// AgentsSync sends what this computer serves and gets the content back.
func (c *Client) AgentsSync(ctx context.Context, req *AgentsSyncRequest) (*AgentsSync, error) {
	var s AgentsSync
	if err := c.doLimit(ctx, http.MethodPost, "/gateway/v1/agents/sync", req, &s, syncAnswerLimit(req)); err != nil {
		return nil, err
	}
	return &s, nil
}

// AgentsFileReport is the state of one agent file on this computer.
type AgentsFileReport struct {
	Slot   string   `json:"slot"`
	Level  string   `json:"level"` // "user" or "project"
	Apps   []string `json:"apps"`
	Repo   string   `json:"repo,omitempty"`
	Path   string   `json:"path"`
	State  string   `json:"state"`
	Detail string   `json:"detail,omitempty"`
}

// AgentsHookReport is the state of one hook for one app on this computer.
type AgentsHookReport struct {
	ID              string `json:"id"`
	App             string `json:"app"`
	ApprovedVersion *int   `json:"approved_version"`
	PendingVersion  *int   `json:"pending_version"`
	State           string `json:"state"`
	Detail          string `json:"detail,omitempty"`
}

// AgentsReport is what a device tells the hub after a sync.
type AgentsReport struct {
	Revision int64              `json:"revision"`
	Apps     []AgentsApp        `json:"apps"`
	Files    []AgentsFileReport `json:"files"`
	Hooks    []AgentsHookReport `json:"hooks"`
}

// AgentsReport sends the state of this computer's agent files and hooks.
func (c *Client) AgentsReport(ctx context.Context, r *AgentsReport) error {
	return c.do(ctx, http.MethodPost, "/gateway/v1/agents/report", r, nil)
}
