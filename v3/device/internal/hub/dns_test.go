package hub

import (
	"context"
	"encoding/binary"
	"io"
	"net"
	"strings"
	"sync"
	"testing"
)

// fakeDNS answers A queries from a script and replaces net.DefaultResolver
// (which the hub client and Go's own dialer both use) for one test. Each
// name's answers are given in order; the last one repeats. AAAA queries get
// no answer.
type fakeDNS struct {
	mu      sync.Mutex
	answers map[string][]string
	asked   map[string]int
}

func useFakeDNS(t *testing.T, answers map[string][]string) *fakeDNS {
	t.Helper()
	d := &fakeDNS{answers: answers, asked: map[string]int{}}
	old := net.DefaultResolver
	net.DefaultResolver = &net.Resolver{
		PreferGo: true,
		Dial: func(ctx context.Context, network, address string) (net.Conn, error) {
			client, server := net.Pipe()
			go d.serve(server)
			return client, nil
		},
	}
	t.Cleanup(func() { net.DefaultResolver = old })
	return d
}

// serve speaks DNS over a stream (two-byte length prefix), as Go's resolver
// does on a connection that is not a PacketConn.
func (d *fakeDNS) serve(c net.Conn) {
	defer c.Close()
	for {
		var n uint16
		if err := binary.Read(c, binary.BigEndian, &n); err != nil {
			return
		}
		msg := make([]byte, n)
		if _, err := io.ReadFull(c, msg); err != nil || len(msg) < 12 {
			return
		}
		// The question: labels, then type and class.
		i := 12
		var labels []string
		for i < len(msg) && msg[i] != 0 {
			l := int(msg[i])
			labels = append(labels, string(msg[i+1:i+1+l]))
			i += 1 + l
		}
		i++ // the root label
		qtype := binary.BigEndian.Uint16(msg[i:])
		question := msg[12 : i+4]
		name := strings.ToLower(strings.Join(labels, "."))

		var ips []net.IP
		if qtype == 1 {
			d.mu.Lock()
			if list, ok := d.answers[name]; ok && len(list) > 0 {
				k := d.asked[name]
				if k >= len(list) {
					k = len(list) - 1
				}
				d.asked[name]++
				ips = append(ips, net.ParseIP(list[k]).To4())
			}
			d.mu.Unlock()
		}
		out := make([]byte, 12, 512)
		copy(out[0:2], msg[0:2])                              // ID
		binary.BigEndian.PutUint16(out[2:], 0x8180)           // response, RD, RA, NOERROR
		binary.BigEndian.PutUint16(out[4:], 1)                // one question
		binary.BigEndian.PutUint16(out[6:], uint16(len(ips))) // answers
		out = append(out, question...)
		for _, ip := range ips {
			out = append(out, 0xc0, 12, 0, 1, 0, 1, 0, 0, 0, 0, 0, 4)
			out = append(out, ip...)
		}
		frame := binary.BigEndian.AppendUint16(nil, uint16(len(out)))
		if _, err := c.Write(append(frame, out...)); err != nil {
			return
		}
	}
}
