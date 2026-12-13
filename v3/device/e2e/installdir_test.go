//go:build e2e

package e2e

import (
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

// install.sh and install.ps1 accept PALAIA_INSTALL_DIR; set to the config
// folder, the program lives among its own state. The first `palaia status`
// used to make every entry there 0600, its own program included, and the
// next call failed (exit 126). Every call must still start, and the
// program keeps its mode.
func TestProgramInstalledIntoItsConfigFolderKeepsRunning(t *testing.T) {
	d := newDevice(t, filepath.Join(t.TempDir(), "no-roots.pem"))
	if err := os.MkdirAll(d.cfg, 0o755); err != nil {
		t.Fatal(err)
	}
	program := filepath.Join(d.cfg, exe("palaia"))
	copyFile(t, palaiaBin, program)
	for i := range 3 {
		c := exec.Command(program, "status")
		c.Env, c.Dir = d.env, d.home
		out, err := c.CombinedOutput()
		var exit *exec.ExitError
		if err != nil && !errors.As(err, &exit) {
			t.Fatalf("call %d: the program in its config folder no longer starts: %v", i+1, err)
		}
		if !strings.Contains(string(out), "not signed in") {
			t.Fatalf("call %d: %v\n%s", i+1, err, out)
		}
		if runtime.GOOS != "windows" {
			info, err := os.Stat(program)
			if err != nil {
				t.Fatal(err)
			}
			if info.Mode().Perm() != 0o755 {
				t.Fatalf("call %d left the program %o, want 755", i+1, info.Mode().Perm())
			}
		}
	}
}

func copyFile(t *testing.T, from, to string) {
	t.Helper()
	in, err := os.Open(from)
	if err != nil {
		t.Fatal(err)
	}
	defer in.Close()
	out, err := os.OpenFile(to, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o755)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := io.Copy(out, in); err != nil {
		t.Fatal(err)
	}
	if err := out.Close(); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(to, 0o755); err != nil {
		t.Fatal(err)
	}
}
