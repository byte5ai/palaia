//go:build e2etest

package run

import (
	"context"
	"net"
	"os"
	"strings"
)

// The e2e suite builds palaia with the e2etest tag (never a release build):
// PALAIA_E2E_RESOLVE="host=ip,…" points those names at a test server, so
// the tests can reach unbound and forged hosts on every OS without a hosts
// file or DNS. Only the helper's own connections (its tunnels) use it.
func init() {
	names := map[string]string{}
	for _, pair := range strings.Split(os.Getenv("PALAIA_E2E_RESOLVE"), ",") {
		if host, ip, ok := strings.Cut(strings.TrimSpace(pair), "="); ok {
			names[strings.ToLower(host)] = ip
		}
	}
	if len(names) == 0 {
		return
	}
	d := &net.Dialer{}
	testDial = func(ctx context.Context, network, addr string) (net.Conn, error) {
		if host, port, err := net.SplitHostPort(addr); err == nil {
			if ip, ok := names[strings.ToLower(host)]; ok {
				addr = net.JoinHostPort(ip, port)
			}
		}
		return d.DialContext(ctx, network, addr)
	}
}
