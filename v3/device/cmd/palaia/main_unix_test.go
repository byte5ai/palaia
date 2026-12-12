//go:build !windows

package main

import (
	"bufio"
	"syscall"
	"testing"
	"time"
)

// On Windows there are no signals to pass on: Ctrl+C reaches the child
// through the console it shares with palaia.

func TestRunPassesSignalsToTheChild(t *testing.T) {
	d := signedIn(t)
	for _, sig := range []syscall.Signal{syscall.SIGTERM, syscall.SIGINT, syscall.SIGHUP} {
		c := d.palaia("run", "--", "sh", "-c", `trap 'echo got-TERM; exit 7' TERM; trap 'echo got-INT; exit 8' INT; trap 'echo got-HUP; exit 9' HUP; echo ready; while :; do sleep 0.05; done`)
		// Its own process group, as a supervisor would start it: no terminal
		// delivers the signal to the child as well.
		c.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
		pipe, _ := c.StdoutPipe()
		if err := c.Start(); err != nil {
			t.Fatal(err)
		}
		sc := bufio.NewScanner(pipe)
		if !sc.Scan() || sc.Text() != "ready" {
			t.Fatalf("child did not start: %q", sc.Text())
		}
		_ = c.Process.Signal(sig)
		got := ""
		if sc.Scan() {
			got = sc.Text()
		}
		done := make(chan struct{})
		go func() { _ = c.Wait(); close(done) }()
		select {
		case <-done:
		case <-time.After(10 * time.Second):
			_ = c.Process.Kill()
			t.Fatalf("%v: palaia did not end", sig)
		}
		name := map[syscall.Signal]string{syscall.SIGTERM: "TERM", syscall.SIGINT: "INT", syscall.SIGHUP: "HUP"}[sig]
		want := map[string]int{"TERM": 7, "INT": 8, "HUP": 9}[name]
		if got != "got-"+name || c.ProcessState.ExitCode() != want {
			t.Errorf("%v: child said %q, palaia exited %d", sig, got, c.ProcessState.ExitCode())
		}
	}
}

func TestRunReportsAChildKilledBySignalAs128PlusN(t *testing.T) {
	d := signedIn(t)
	_, code := d.out(t, "run", "--", "sh", "-c", "kill -KILL $$")
	if code != 128+9 {
		t.Errorf("exit %d, want 137", code)
	}
}
