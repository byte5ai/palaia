package state

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// errInjected is a step that fails (a full disk); errEnded a process that
// ended at a step: that step and every later one do nothing.
var (
	errInjected = errors.New("injected: no space left on device")
	errEnded    = errors.New("injected: the process ended here")
)

// Injector fails the FailAt-th step of a save (0-based) once, or, with
// End, ends the process there. It records every step it saw.
type Injector struct {
	FailAt int
	End    bool
	Steps  []string
	ended  bool
}

func (in *Injector) hook(step, path string) error {
	if in.ended {
		return errEnded
	}
	index := len(in.Steps)
	in.Steps = append(in.Steps, step+" "+filepath.Base(path))
	if index != in.FailAt {
		return nil
	}
	if in.End {
		in.ended = true
		return errEnded
	}
	return errInjected
}

// Install makes in the Fault hook for the rest of the test.
func (in *Injector) Install(t *testing.T) {
	t.Helper()
	Fault = in.hook
	t.Cleanup(func() { Fault = nil })
}

// Restart is what the next run of palaia does first: Dir, which removes
// the temporary files a save that ended midway left (once they are old;
// here they are made old).
func Restart(t *testing.T, dir string) {
	t.Helper()
	Fault = nil
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	old := time.Now().Add(-2 * staleTemp)
	for _, e := range entries {
		if strings.HasPrefix(e.Name(), ".tmp-") {
			if err := os.Chtimes(filepath.Join(dir, e.Name()), old, old); err != nil {
				t.Fatal(err)
			}
		}
	}
	if _, err := Dir(false); err != nil {
		t.Fatal(err)
	}
	for _, e := range mustReadDir(t, dir) {
		if strings.HasPrefix(e.Name(), ".tmp-") {
			t.Errorf("left %s behind after the restart", e.Name())
		}
	}
}

func mustReadDir(t *testing.T, dir string) []os.DirEntry {
	t.Helper()
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	return entries
}

func signedIn(t *testing.T) string {
	t.Helper()
	dir := filepath.Join(t.TempDir(), "palaia")
	t.Setenv(DirEnv, dir)
	if err := Save(&Device{Hub: "https://hub.example", ID: "dev_1"}); err != nil {
		t.Fatal(err)
	}
	return dir
}

// SPEC-707 for the device program: a save of the sign-in record that fails
// at any step, or whose process ends there, leaves the record before or
// after it, readable at the next start, and no temporary file. A failure
// reported before the rename leaves the record before.
func TestASaveFailedOrCutOffAtAnyStepLeavesTheOldOrTheNewRecord(t *testing.T) {
	counter := &Injector{FailAt: -1}
	signedIn(t)
	counter.Install(t)
	if err := Save(&Device{Hub: "https://other.example", ID: "dev_2"}); err != nil {
		t.Fatal(err)
	}
	Fault = nil
	if len(counter.Steps) < 6 {
		t.Fatalf("too few steps seen: %v", counter.Steps)
	}
	for _, end := range []bool{false, true} {
		for i, step := range counter.Steps {
			mode := map[bool]string{false: "error", true: "process end"}[end]
			t.Run(fmt.Sprintf("%s at %s", mode, step), func(t *testing.T) {
				dir := signedIn(t)
				in := &Injector{FailAt: i, End: end}
				in.Install(t)
				if err := Save(&Device{Hub: "https://other.example", ID: "dev_2"}); err == nil {
					t.Fatal("the save did not report the failed step")
				}
				Restart(t, dir)
				got, err := Load()
				if err != nil {
					t.Fatalf("the record cannot be read after the restart: %v", err)
				}
				switch {
				case got.ID == "dev_1":
				case got.ID == "dev_2":
					if !end && !strings.HasPrefix(step, "sync-dir") {
						t.Errorf("a failure reported at %s left the new record", step)
					}
				default:
					t.Fatalf("the record is neither before nor after: %+v", got)
				}
			})
		}
	}
}
