//go:build windows

package run

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/byte5ai/palaia/v3/device/internal/dacltest"
)

// B16: the run's folder (CURL_HOME on Windows), its trust files and the
// .curlrc, which repeats the person's own curlrc with any credentials in it,
// are readable only by the user, even when the system's temporary folder
// lets everyone read what is created in it. Nobody else may read the
// curlrc or swap the trust bundle the child trusts.
func TestTheRunFilesAreReadableOnlyByTheUserInATempFolderOthersMayRead(t *testing.T) {
	tmp := t.TempDir()
	dacltest.EveryoneReads(t, tmp)
	t.Setenv("TMP", tmp)
	t.Setenv("TEMP", tmp)
	own := t.TempDir()
	if err := os.WriteFile(filepath.Join(own, ".curlrc"), []byte("user = me:secret\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("CURL_HOME", own)

	dir, files, err := writeRunFiles([]byte("roots\n"), []byte("ca\n"))
	if dir != "" {
		defer os.RemoveAll(dir)
	}
	if err != nil {
		t.Fatal(err)
	}
	if filepath.Dir(dir) != tmp {
		t.Fatalf("%s is not in %s", dir, tmp)
	}
	if files.CurlHome != dir {
		t.Fatalf("CURL_HOME %q, want %q", files.CurlHome, dir)
	}
	curlrc := filepath.Join(dir, ".curlrc")
	if raw, err := os.ReadFile(curlrc); err != nil || len(raw) == 0 {
		t.Fatalf("%q %v", raw, err)
	}
	for _, p := range []string{dir, files.Bundle, files.CA, curlrc} {
		dacltest.OnlyTheUser(t, p)
	}
}
