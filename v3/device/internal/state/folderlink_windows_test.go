//go:build windows

package state_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// #993 on Windows: a symbolic link in place of the config folder is
// refused, never followed: nothing is restricted, read or removed in the
// folder it points to.
func TestALinkInPlaceOfTheFolderIsRefusedOnWindows(t *testing.T) {
	foreign := filepath.Join(t.TempDir(), "foreign")
	if err := os.Mkdir(foreign, 0o755); err != nil {
		t.Fatal(err)
	}
	record := filepath.Join(foreign, "device.json")
	if err := os.WriteFile(record, []byte(`{"hub":"https://hub.example"}`), 0o644); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(t.TempDir(), "palaia")
	if err := os.Symlink(foreign, link); err != nil {
		t.Skipf("cannot make a folder link here: %v", err)
	}
	t.Setenv(state.DirEnv, link)
	if _, err := state.Dir(false); err == nil || !strings.Contains(err.Error(), "is a link") {
		t.Errorf("state.Dir went on through a link: %v", err)
	}
	if err := state.Clear(); err == nil || !strings.Contains(err.Error(), "is a link") {
		t.Errorf("state.Clear went on through a link: %v", err)
	}
	if _, err := os.Stat(record); err != nil {
		t.Errorf("the folder behind the link lost its file: %v", err)
	}
}
