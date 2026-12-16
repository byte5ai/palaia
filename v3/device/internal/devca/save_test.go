package devca

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

var (
	errInjected = errors.New("injected: no space left on device")
	errEnded    = errors.New("injected: the process ended here")
)

// injector fails the failAt-th disk step of a save once, or with end ends
// the process there (every later step does nothing).
type injector struct {
	failAt int
	end    bool
	ended  bool
	steps  []string
}

func (in *injector) hook(step, path string) error {
	if in.ended {
		return errEnded
	}
	index := len(in.steps)
	in.steps = append(in.steps, step+" "+filepath.Base(path))
	if index != in.failAt {
		return nil
	}
	if in.end {
		in.ended = true
		return errEnded
	}
	return errInjected
}

func withCA(t *testing.T) (string, []string) {
	t.Helper()
	dir := t.TempDir()
	t.Setenv(state.DirEnv, dir)
	ca, created, err := LoadOrCreate([]string{"old.example"})
	if err != nil || !created {
		t.Fatalf("no CA to start from (%v)", err)
	}
	return dir, ca.Fingerprints()
}

// restart is what the next run does before it uses the CA: Dir (which
// removes old temporary files; those left here are made old) and the
// completion or discarding of a cut-off save.
func restart(t *testing.T, dir string) *CA {
	t.Helper()
	state.Fault = nil
	old := time.Now().Add(-time.Hour)
	for _, e := range mustList(t, dir) {
		if strings.HasPrefix(e, ".tmp-") {
			if err := os.Chtimes(filepath.Join(dir, e), old, old); err != nil {
				t.Fatal(err)
			}
		}
	}
	if _, err := state.Dir(false); err != nil {
		t.Fatal(err)
	}
	if err := finishSave(dir); err != nil {
		t.Fatalf("an interrupted save could not be finished: %v", err)
	}
	ca, err := load()
	if err != nil {
		t.Fatalf("no whole CA after the restart: %v", err)
	}
	for _, e := range mustList(t, dir) {
		if strings.HasPrefix(e, ".tmp-") || strings.HasSuffix(e, nextSuffix) {
			t.Errorf("left %s behind after the restart", e)
		}
	}
	return ca
}

func mustList(t *testing.T, dir string) []string {
	t.Helper()
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	var names []string
	for _, e := range entries {
		names = append(names, e.Name())
	}
	return names
}

// SPEC-707 (#981): the key, the certificates and the host list of the
// device CA change as one. A new CA whose save fails at any step, or whose
// process ends there, leaves the CA before (the one the system trusts,
// whole) or the new one, whole, at the next start: never a key of one with
// the certificate of the other, which made the next run create yet another
// CA. Writing ca.json aside is the commit: everything is aside then, and
// the next start completes the save. A failure up to it leaves the old CA.
func TestACASaveFailedOrCutOffAtAnyStepKeepsAWholeCA(t *testing.T) {
	withCA(t)
	counter := &injector{failAt: -1}
	state.Fault = counter.hook
	_, created, err := LoadOrCreate([]string{"new.example"})
	state.Fault = nil
	if err != nil || !created {
		t.Fatalf("the new CA was not saved (%v)", err)
	}
	commit := slices.IndexFunc(counter.steps, func(s string) bool {
		return s == "rename ca.json.next"
	})
	if commit < 0 || len(counter.steps) < 20 {
		t.Fatalf("unexpected steps: %v", counter.steps)
	}
	for _, end := range []bool{false, true} {
		for i, step := range counter.steps {
			mode := map[bool]string{false: "error", true: "process end"}[end]
			t.Run(fmt.Sprintf("%s at %d %s", mode, i, step), func(t *testing.T) {
				dir, before := withCA(t)
				in := &injector{failAt: i, end: end}
				state.Fault = in.hook
				t.Cleanup(func() { state.Fault = nil })
				if _, _, err := LoadOrCreate([]string{"new.example"}); err == nil {
					t.Fatal("the save did not report the failed step")
				}
				ca := restart(t, dir)
				switch {
				case slices.Equal(ca.Fingerprints(), before):
					if !slices.Equal(ca.Hosts, []string{"old.example"}) {
						t.Fatalf("the old CA came back with other hosts: %v", ca.Hosts)
					}
				case slices.Equal(ca.Hosts, []string{"new.example"}):
					if i <= commit {
						t.Errorf("a save cut off at %s, before its commit, replaced the CA", step)
					}
				default:
					t.Fatalf("the CA is neither the old nor the new one: %v", ca.Hosts)
				}
			})
		}
	}
}

// Issue #1046: a second device program waits for the first one's save of
// the CA instead of discarding its ".next" files or publishing a mix of two
// generations: recovery, creation and publication share one lock.
func TestLoadOrCreateWaitsForAnotherProgramsSave(t *testing.T) {
	dir, before := withCA(t)
	unlock, err := state.Lock(state.CALock)
	if err != nil {
		t.Fatal(err)
	}
	// What the other program has written aside so far: one ".next" file.
	if err := state.WriteFileAtomic(filepath.Join(dir, "ca-key.pem.next"), []byte("half"), 0o600); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() {
		_, _, err := LoadOrCreate([]string{"new.example"})
		done <- err
	}()
	select {
	case err := <-done:
		unlock()
		t.Fatalf("LoadOrCreate ran while another program held the CA (%v)", err)
	case <-time.After(300 * time.Millisecond):
	}
	if _, err := os.Lstat(filepath.Join(dir, "ca-key.pem.next")); err != nil {
		unlock()
		t.Fatalf("the other program's save was touched: %v", err)
	}
	// The other program's save ends (here: cut off) and releases the lock.
	unlock()
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	ca := restart(t, dir)
	if !slices.Equal(ca.Hosts, []string{"new.example"}) || slices.Equal(ca.Fingerprints(), before) {
		t.Fatalf("not the new CA: %v", ca.Hosts)
	}
}
