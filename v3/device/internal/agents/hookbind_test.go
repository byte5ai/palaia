package agents

import (
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
)

// entryArgs are the `palaia agents …` arguments of palaia's entries under
// event in an app's hook config (Claude Code, Codex and Gemini CLI shape),
// as the app passes them when it runs the entry.
func (w *world) entryArgs(path, event string) [][]string {
	w.t.Helper()
	var cfg struct {
		Hooks map[string][]struct {
			Hooks []struct {
				Command string `json:"command"`
			} `json:"hooks"`
		} `json:"hooks"`
	}
	if err := json.Unmarshal([]byte(read(w.t, path)), &cfg); err != nil {
		w.t.Fatalf("%s: %v", path, err)
	}
	prefix := `"` + w.program + `" agents `
	var out [][]string
	for _, g := range cfg.Hooks[event] {
		for _, h := range g.Hooks {
			if rest, ok := strings.CutPrefix(h.Command, prefix); ok {
				out = append(out, strings.Fields(rest))
			}
		}
	}
	return out
}

// runEntry runs one hook entry the way its app does: the entry's own
// arguments, the app's stdin.
func (w *world) runEntry(args []string) (code int, stderr string) {
	w.t.Helper()
	code, _, errs := w.run("", args...)
	return code, errs
}

// The reported path (#1269, item 7): an approved Claude Code entry stays in
// a hook config the person paused; the hook is disabled at the hub and
// synced, then enabled again for Codex only, on another event and with a
// new command, and approved. The old Claude Code entry must not start the
// new command: it was approved for Codex on "stop", not for Claude Code
// before every tool call.
func TestAnOldEntryInAPausedConfigNeverRunsANewCommand(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("the commands below are sh")
	}
	w := newWorld(t)
	for _, dir := range []string{w.claude, w.codex} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	marker := filepath.Join(w.home, "ran")
	setHook := func(h *fakehub.AgentsHook) {
		w.h.SetAgents(func(a *fakehub.Agents) {
			a.Hooks = nil
			if h != nil {
				a.Hooks = []fakehub.AgentsHook{*h}
			}
		})
	}
	setHook(&fakehub.AgentsHook{ID: "h-1", Name: "guard", Event: "pre_tool_use", Command: "echo v1 > " + marker,
		TimeoutS: 30, Apps: []string{appClaude}, Version: 1, SHA: "x"})
	w.must("", "setup", "--app", appClaude, "--app", appCodex, "--no-hook", "--no-files", "--yes")
	w.must("", "approve", "--yes")
	claudeCfg := filepath.Join(w.claude, "settings.json")
	codexCfg := filepath.Join(w.codex, "hooks.json")
	old := w.entryArgs(claudeCfg, "PreToolUse")
	if len(old) != 1 {
		t.Fatalf("Claude Code entries %v in:\n%s", old, read(t, claudeCfg))
	}
	t.Setenv("PATH", "/usr/bin:/bin")
	if code, errs := w.runEntry(old[0]); code != 0 || read(t, marker) != "v1\n" {
		t.Fatalf("approved v1: exit %d %q", code, errs)
	}
	if err := os.Remove(marker); err != nil {
		t.Fatal(err)
	}

	// The person keeps their own version of Claude Code's hook config.
	w.must("", "resolve", claudeCfg, "--keep-mine")
	// Disabled at the hub: the approval goes, the paused file keeps the entry.
	setHook(nil)
	w.must("", "sync", "--quiet")
	if l := w.local(); l.Approved["h-1"] != nil || l.Pending["h-1"] != nil {
		t.Fatalf("approved %+v pending %+v", l.Approved, l.Pending)
	}
	if got := w.entryArgs(claudeCfg, "PreToolUse"); len(got) != 1 {
		t.Fatalf("the paused config lost palaia's entry:\n%s", read(t, claudeCfg))
	}
	// Enabled again, for Codex only, on "stop", with a new command.
	setHook(&fakehub.AgentsHook{ID: "h-1", Name: "guard", Event: "stop", Command: "echo v2 > " + marker,
		TimeoutS: 30, Apps: []string{appCodex}, Version: 2, SHA: "y"})
	w.must("", "sync", "--quiet")
	w.must("", "approve", "--yes")
	if a := w.local().Approved["h-1"]; a == nil || a.Version != 2 {
		t.Fatalf("approved %+v", a)
	}

	// The old Claude Code entry runs nothing.
	code, errs := w.runEntry(old[0])
	if code != 0 || !strings.Contains(errs, "not run") {
		t.Errorf("old Claude Code entry: exit %d %q", code, errs)
	}
	if raw, err := os.ReadFile(marker); err == nil {
		t.Errorf("the old Claude Code PreToolUse entry ran the command approved for Codex on stop: %q", raw)
	}
	// Codex's own "stop" entry runs version 2.
	stop := w.entryArgs(codexCfg, "Stop")
	if len(stop) != 1 {
		t.Fatalf("Codex entries %v in:\n%s", stop, read(t, codexCfg))
	}
	if code, errs := w.runEntry(stop[0]); code != 0 || read(t, marker) != "v2\n" {
		t.Errorf("Codex stop entry: exit %d %q", code, errs)
	}
}

// A hook config palaia wrote at an earlier place (CODEX_HOME moved) and the
// person paused keeps its old entry. A new version approved for the config
// at the new place must not run from it.
func TestAnEntryInAnEarlierConfigNeverRunsANewCommand(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("the commands below are sh")
	}
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(w.home, "ran")
	hook := func(version int, event, cmd string) {
		w.h.SetAgents(func(a *fakehub.Agents) {
			a.Hooks = []fakehub.AgentsHook{{ID: "h-1", Name: "guard", Event: event, Command: cmd,
				TimeoutS: 30, Apps: []string{appCodex}, Version: version, SHA: "x"}}
		})
	}
	hook(1, "pre_tool_use", "echo v1 > "+marker)
	w.must("", "setup", "--app", appCodex, "--no-hook", "--no-files", "--yes")
	w.must("", "approve", "--yes")
	oldCfg := filepath.Join(w.codex, "hooks.json")
	old := w.entryArgs(oldCfg, "PreToolUse")
	if len(old) != 1 {
		t.Fatalf("entries %v in:\n%s", old, read(t, oldCfg))
	}
	w.must("", "resolve", oldCfg, "--keep-mine")
	moved := filepath.Join(w.home, "codex-elsewhere")
	if err := os.MkdirAll(moved, 0o755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("CODEX_HOME", moved)
	hook(2, "stop", "echo v2 > "+marker)
	w.must("", "sync", "--quiet")
	w.must("", "approve", "--yes")
	if a := w.local().Approved["h-1"]; a == nil || a.Version != 2 {
		t.Fatalf("approved %+v", a)
	}
	if got := w.entryArgs(oldCfg, "PreToolUse"); len(got) != 1 {
		t.Fatalf("the paused earlier config lost palaia's entry:\n%s", read(t, oldCfg))
	}
	t.Setenv("PATH", "/usr/bin:/bin")
	if code, errs := w.runEntry(old[0]); code != 0 || !strings.Contains(errs, "not run") {
		t.Errorf("entry in the earlier config: exit %d %q", code, errs)
	}
	if raw, err := os.ReadFile(marker); err == nil {
		t.Errorf("the earlier config's PreToolUse entry ran version 2, approved for stop: %q", raw)
	}
	stop := w.entryArgs(filepath.Join(moved, "hooks.json"), "Stop")
	if len(stop) != 1 {
		t.Fatalf("entries at the new place: %v", stop)
	}
	if code, errs := w.runEntry(stop[0]); code != 0 || read(t, marker) != "v2\n" {
		t.Errorf("new entry: exit %d %q", code, errs)
	}
}

// What an entry may run is bound to the app and the approved version it was
// written for: an entry an earlier palaia wrote (only the id), an entry
// whose app or binding is not the approved one, and an entry for an app no
// longer served here run nothing.
func TestAHookEntryRunsOnlyTheVersionItWasWrittenFor(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("the commands below are sh")
	}
	w := newWorld(t)
	for _, dir := range []string{w.claude, w.codex} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	marker := filepath.Join(w.home, "ran")
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Hooks = []fakehub.AgentsHook{{ID: "h-1", Name: "guard", Event: "pre_tool_use", Matcher: "Bash", Command: "echo ran >> " + marker,
			TimeoutS: 30, Apps: []string{appClaude}, Version: 1, SHA: "x"}}
	})
	w.must("", "setup", "--app", appClaude, "--app", appCodex, "--no-hook", "--no-files", "--yes")
	w.must("", "approve", "--yes")
	entries := w.entryArgs(filepath.Join(w.claude, "settings.json"), "PreToolUse")
	if len(entries) != 1 {
		t.Fatalf("entries %v", entries)
	}
	good := entries[0]
	t.Setenv("PATH", "/usr/bin:/bin")
	if code, errs := w.runEntry(good); code != 0 || read(t, marker) != "ran\n" {
		t.Fatalf("the entry as written: exit %d %q", code, errs)
	}
	if err := os.Remove(marker); err != nil {
		t.Fatal(err)
	}
	with := func(flag, value string) []string {
		out := append([]string{}, good...)
		for i := range out {
			if out[i] == flag {
				out[i+1] = value
			}
		}
		return out
	}
	sha := ""
	for i := range good {
		if good[i] == "--sha" {
			sha = good[i+1]
		}
	}
	for name, args := range map[string][]string{
		"only the id (an earlier palaia)": {"hook", "h-1"},
		"another app":                     with("--app", appCodex),
		"another binding":                 with("--sha", strings.Repeat("0", len(sha))),
		"an unknown app":                  with("--app", "nonsense"),
		"an extra argument":               append(append([]string{}, good...), "--extra"),
	} {
		if code, errs := w.runEntry(args); code != 0 || !strings.Contains(errs, "not run") {
			t.Errorf("%s: exit %d %q", name, code, errs)
		}
		if raw, err := os.ReadFile(marker); err == nil {
			t.Fatalf("%s ran the approved command: %q", name, raw)
		}
	}
	// Claude Code no longer served here: its entry runs nothing, even where
	// palaia could not take it out.
	l := w.local()
	delete(l.Apps, appClaude)
	if err := l.save(); err != nil {
		t.Fatal(err)
	}
	if code, errs := w.runEntry(good); code != 0 || !strings.Contains(errs, "not run") {
		t.Errorf("app not served: exit %d %q", code, errs)
	}
	if raw, err := os.ReadFile(marker); err == nil {
		t.Errorf("an entry for an app not served here ran: %q", raw)
	}
}
