package run

import (
	"os"
	"path/filepath"
	"strings"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// Windows' own curl.exe uses Schannel, and curl ignores CURL_CA_BUNDLE and
// SSL_CERT_FILE with Schannel (src/tool_operate.c, cacertpaths). It does read
// a `cacert` line from its config file, which is the same as --cacert and is
// honoured with Schannel (config2setopts.c → CURLOPT_CAINFO). curl looks for
// that file in CURL_HOME first (src/tool_findfile.c, conf_list). So on
// Windows `palaia run` points CURL_HOME at its per-run folder, whose
// .curlrc names the per-run bundle and then repeats the person's own curlrc
// word for word, so their settings still apply (a later line wins, so their
// own `cacert`, if any, also wins). CURL_HOME is read for nothing else that
// matters here: .netrc comes from NETRC/HOME/USERPROFILE (lib/netrc.c), and
// the known_hosts lookup simply moves on when the folder has none.

// curlrcFinder mirrors curl's findfile(".curlrc", CURLRC_DOTSCORE) on
// Windows, then the folder of curl.exe (tool_parsecfg.c).
type curlrcFinder struct {
	getenv  func(string) string
	exists  func(string) bool
	exeDir  string // folder of the curl.exe the child would run, or ""
	windows bool
}

type confEntry struct {
	env, appendPath string
	withoutDot      bool
}

func (f curlrcFinder) find() string {
	list := []confEntry{{"CURL_HOME", "", false}, {"XDG_CONFIG_HOME", "", true}, {"HOME", "", false}}
	dotscore := 1
	if f.windows {
		dotscore = 2
		list = append(list, confEntry{"USERPROFILE", "", false}, confEntry{"APPDATA", "", false},
			confEntry{"USERPROFILE", `\Application Data`, false})
	}
	list = append(list, confEntry{"CURL_HOME", "/.config", true}, confEntry{"HOME", "/.config", true})
	sep := "/"
	if f.windows {
		sep = `\`
	}
	check := func(home, name string, dots int) string {
		prefixes := []string{""}
		if dots > 0 {
			prefixes = []string{"."}
			if dots > 1 {
				prefixes = append(prefixes, "_")
			}
			name = name[1:]
		}
		for _, p := range prefixes {
			if c := home + sep + p + name; f.exists(c) {
				return c
			}
		}
		return ""
	}
	for _, e := range list {
		home := f.getenv(e.env)
		if home == "" {
			continue
		}
		home += e.appendPath
		name := ".curlrc"
		if e.withoutDot {
			if dotscore == 0 {
				continue
			}
			name = "curlrc"
			dotscore = 0
			if p := check(home, name, 0); p != "" {
				return p
			}
			continue
		}
		if p := check(home, name, dotscore); p != "" {
			return p
		}
	}
	if f.windows && f.exeDir != "" {
		for _, n := range []string{".curlrc", "_curlrc"} {
			if c := filepath.Join(f.exeDir, n); f.exists(c) {
				return c
			}
		}
	}
	return ""
}

// curlQuote writes s as a quoted curlrc value (tool_parsecfg.c unslashquote).
func curlQuote(s string) string {
	return `"` + strings.NewReplacer(`\`, `\\`, `"`, `\"`).Replace(s) + `"`
}

// writeCurlHome creates dir/.curlrc for the run: the bundle first, then the
// person's own curlrc unchanged.
func writeCurlHome(dir, bundle string, f curlrcFinder) error {
	content := "# Written by `palaia run` for this run only; removed afterwards.\n" +
		"cacert = " + curlQuote(bundle) + "\n"
	if own := f.find(); own != "" {
		raw, err := os.ReadFile(own)
		if err != nil {
			return err
		}
		content += "# Your own curl settings, from " + own + ":\n" + string(raw) + "\n"
	}
	return state.WriteFileAtomic(filepath.Join(dir, ".curlrc"), []byte(content), 0o600)
}
