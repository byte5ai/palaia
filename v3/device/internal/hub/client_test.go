package hub

import "testing"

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
