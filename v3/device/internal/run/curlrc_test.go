package run

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func finder(env map[string]string, files ...string) curlrcFinder {
	set := map[string]bool{}
	for _, f := range files {
		set[f] = true
	}
	return curlrcFinder{
		getenv:  func(k string) string { return env[k] },
		exists:  func(p string) bool { return set[p] },
		exeDir:  `C:\curl`,
		windows: true,
	}
}

func TestCurlrcLookupFollowsCurlsOrderOnWindows(t *testing.T) {
	env := map[string]string{"HOME": `C:\h`, "USERPROFILE": `C:\u`, "APPDATA": `C:\a`}
	cases := []struct {
		files []string
		want  string
	}{
		{[]string{`C:\u\.curlrc`, `C:\h\_curlrc`}, `C:\h\_curlrc`}, // HOME before USERPROFILE
		{[]string{`C:\h\_curlrc`, `C:\h\.curlrc`}, `C:\h\.curlrc`}, // dot before underscore
		{[]string{`C:\a\_curlrc`}, `C:\a\_curlrc`},                 // APPDATA
		{[]string{`C:\u\Application Data\.curlrc`}, `C:\u\Application Data\.curlrc`},
		{[]string{`C:\h\.config\curlrc`}, `C:\h\.config\curlrc`},                             // HOME/.config, no XDG set
		{[]string{filepath.Join(`C:\curl`, "_curlrc")}, filepath.Join(`C:\curl`, "_curlrc")}, // next to curl.exe
		{nil, ""},
	}
	for _, c := range cases {
		f := finder(env, c.files...)
		// curl joins "/.config" literally, then the file with DIR_CHAR.
		if c.want == `C:\h\.config\curlrc` {
			f = finder(env, `C:\h/.config\curlrc`)
			c.want = `C:\h/.config\curlrc`
		}
		if got := f.find(); got != c.want {
			t.Errorf("files %v: got %q, want %q", c.files, got, c.want)
		}
	}
}

func TestWithXDGSetOnlyDotCurlrcIsLookedForAfterwards(t *testing.T) {
	// curl's findfile: once XDG_CONFIG_HOME is set, later folders are
	// checked for ".curlrc" only, not "_curlrc".
	env := map[string]string{"XDG_CONFIG_HOME": `C:\x`, "HOME": `C:\h`}
	if got := finder(env, `C:\h\_curlrc`).find(); got != "" {
		t.Errorf("got %q", got)
	}
	if got := finder(env, `C:\x\curlrc`, `C:\h\.curlrc`).find(); got != `C:\x\curlrc` {
		t.Errorf("got %q", got)
	}
}

func TestTheRunCurlrcNamesTheBundleAndKeepsTheOwnSettings(t *testing.T) {
	dir := t.TempDir()
	exeDir := t.TempDir() // the own curlrc sits next to curl.exe here
	if err := os.WriteFile(filepath.Join(exeDir, "_curlrc"), []byte("header = \"X-Mine: 1\"\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	f := curlrcFinder{getenv: func(string) string { return "" }, exists: fileExists, exeDir: exeDir, windows: true}
	if err := writeCurlHome(dir, `C:\Temp\palaia-run-1\trust "b".pem`, f); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(filepath.Join(dir, ".curlrc"))
	if err != nil {
		t.Fatal(err)
	}
	got := string(raw)
	cacert := strings.Index(got, `cacert = "C:\\Temp\\palaia-run-1\\trust \"b\".pem"`)
	mine := strings.Index(got, `header = "X-Mine: 1"`)
	if cacert < 0 || mine < 0 || mine < cacert {
		t.Errorf("curlrc:\n%s", got)
	}
}
