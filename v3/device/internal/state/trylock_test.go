package state

import (
	"path/filepath"
	"testing"
)

// The session-start hook must never wait for a sync that runs elsewhere:
// TryLock gives up at once while the lock is held, and gets it after.
func TestTryLockDoesNotWait(t *testing.T) {
	t.Setenv(DirEnv, filepath.Join(t.TempDir(), "cfg"))
	if _, err := Dir(true); err != nil {
		t.Fatal(err)
	}
	unlock, err := Lock(AgentsLock)
	if err != nil {
		t.Fatal(err)
	}
	if release, ok, err := TryLock(AgentsLock); err != nil || ok {
		if ok {
			release()
		}
		t.Fatalf("TryLock while held: ok=%v err=%v", ok, err)
	}
	unlock()
	release, ok, err := TryLock(AgentsLock)
	if err != nil || !ok {
		t.Fatalf("TryLock when free: ok=%v err=%v", ok, err)
	}
	release()
	if _, _, err := TryLock("other.lock"); err == nil {
		t.Error("TryLock took a name that is not palaia's own file")
	}
}
