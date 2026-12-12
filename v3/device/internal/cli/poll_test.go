package cli

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/hub"
)

// tokenServer answers /device/token with the given answers in order.
func tokenServer(t *testing.T, answers ...string) (*hub.Client, *[]time.Duration) {
	var mu sync.Mutex
	i := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		a := answers[min(i, len(answers)-1)]
		i++
		mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if strings.HasPrefix(a, "pld_") {
			_ = json.NewEncoder(w).Encode(map[string]any{"device_key": a, "device": map[string]string{"id": "dev_1"}})
			return
		}
		w.WriteHeader(400)
		_ = json.NewEncoder(w).Encode(map[string]string{"error": a})
	}))
	t.Cleanup(srv.Close)
	c, err := hub.New(srv.URL, "")
	if err != nil {
		t.Fatal(err)
	}
	var waits []time.Duration
	saved := sleep
	sleep = func(ctx context.Context, d time.Duration) error {
		waits = append(waits, d)
		return ctx.Err()
	}
	t.Cleanup(func() { sleep = saved })
	return c, &waits
}

func TestPollWaitsSlowsDownAndFinishes(t *testing.T) {
	c, waits := tokenServer(t, "authorization_pending", "slow_down", "authorization_pending", "pld_done")
	tok, err := poll(context.Background(), c, &hub.Authorization{DeviceCode: "d", Interval: 5, ExpiresIn: 600})
	if err != nil || tok.DeviceKey != "pld_done" {
		t.Fatalf("%v %v", tok, err)
	}
	want := []time.Duration{5 * time.Second, 5 * time.Second, 10 * time.Second, 10 * time.Second}
	if len(*waits) != len(want) {
		t.Fatalf("waits %v", *waits)
	}
	for i := range want {
		if (*waits)[i] != want[i] {
			t.Errorf("wait %d: %v, want %v (slow_down adds 5 s)", i, (*waits)[i], want[i])
		}
	}
}

func TestPollStopsOnDenialAndExpiry(t *testing.T) {
	for answer, msg := range map[string]string{"access_denied": "denied", "expired_token": "expired"} {
		c, _ := tokenServer(t, "authorization_pending", answer)
		_, err := poll(context.Background(), c, &hub.Authorization{DeviceCode: "d", Interval: 1, ExpiresIn: 600})
		if err == nil || !strings.Contains(err.Error(), msg) {
			t.Errorf("%s: %v", answer, err)
		}
	}
}
