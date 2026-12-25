package agents

import (
	"encoding/json"
	"io/fs"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
)

const claudeOwn = `{
  "model": "opus",
  "permissions": {"allow": ["Bash(ls)"]}
}
`

// snapshot is every file under root with its content, except palaia's own
// config folder.
func snapshot(t *testing.T, root, skip string) map[string]string {
	t.Helper()
	out := map[string]string{}
	err := filepath.WalkDir(root, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if path == skip {
			return filepath.SkipDir
		}
		rel, _ := filepath.Rel(root, path)
		if d.IsDir() {
			out[rel+"/"] = ""
			return nil
		}
		raw, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		out[rel] = string(raw)
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	return out
}

func diffSnap(t *testing.T, before, after map[string]string) {
	t.Helper()
	keys := map[string]bool{}
	for k := range before {
		keys[k] = true
	}
	for k := range after {
		keys[k] = true
	}
	var names []string
	for k := range keys {
		names = append(names, k)
	}
	sort.Strings(names)
	for _, k := range names {
		b, inB := before[k]
		a, inA := after[k]
		switch {
		case !inA:
			t.Errorf("%s is gone", k)
		case !inB:
			t.Errorf("%s was left behind:\n%s", k, a)
		case a != b:
			t.Errorf("%s changed:\n--- before\n%s\n--- after\n%s", k, b, a)
		}
	}
}

func (w *world) hubContent(user map[string]string) {
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Revision = 7
		for k, v := range user {
			a.UserContent[k] = v
		}
	})
}

func TestSetupSyncAndRemoveLeaveNoTrace(t *testing.T) {
	w := newWorld(t)
	write(t, filepath.Join(w.claude, "settings.json"), claudeOwn)
	write(t, filepath.Join(w.claude, "CLAUDE.md"), "# My own rules\n- be brief\n")
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	repo := makeRepo(t, filepath.Join(w.home, "src", "palaia"), "git@github.com:byte5ai/palaia.git")
	write(t, filepath.Join(repo, "AGENTS.md"), "# Repo rules\n")
	before := snapshot(t, w.home, w.cfg)

	w.hubContent(map[string]string{"claude": "Global agent text.", "codex": "Global agent text."})
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Projects["github.com/byte5ai/palaia"] = fakehub.AgentsProject{ID: "palaia", Name: "palaia"}
		a.ProjectContent["palaia"] = map[string]string{"agents": "Project text.", "claude-local": "Project text."}
	})
	out := w.must("", "setup", "--app", "claude-code-cli", "--app", "codex", "--hook", "--files", "--yes")
	if !strings.Contains(out, "/hooks") || !strings.Contains(out, "session-start hook") || !strings.Contains(out, "your own hooks change") {
		t.Errorf("setup does not tell which hooks Codex asks to trust once and which again:\n%s", out)
	}
	if got := read(t, filepath.Join(w.claude, "CLAUDE.md")); got != "# My own rules\n- be brief\n\n"+block("Global agent text.") {
		t.Errorf("CLAUDE.md:\n%s", got)
	}
	if got := read(t, filepath.Join(w.codex, "AGENTS.md")); got != block("Global agent text.") {
		t.Errorf("codex AGENTS.md:\n%s", got)
	}
	settings := read(t, filepath.Join(w.claude, "settings.json"))
	if !strings.HasPrefix(settings, "{\n  \"model\": \"opus\",\n  \"permissions\": {\"allow\": [\"Bash(ls)\"]},\n  \"hooks\": {") ||
		!strings.Contains(settings, `"command": `+jsonString(t, `"`+w.program+`" agents hook briefing --app claude-code-cli`)) {
		t.Errorf("settings.json:\n%s", settings)
	}
	if hooks := read(t, filepath.Join(w.codex, "hooks.json")); !strings.Contains(hooks, `agents hook briefing --app codex`) {
		t.Errorf("codex hooks.json:\n%s", hooks)
	}
	// The sync request names the slots and that rules come by hook.
	syncs := w.h.AgentsSyncs()
	if len(syncs) != 1 || syncs[0].Revision != nil || len(syncs[0].UserSlots) != 2 {
		t.Fatalf("sync requests %+v", syncs)
	}
	for _, s := range syncs[0].UserSlots {
		if s.IncludeRules || len(s.Apps) != 1 {
			t.Errorf("slot %+v", s)
		}
	}
	rep := w.h.AgentsReports()
	if len(rep) != 1 || rep[0].Revision != 7 || len(rep[0].Files) != 2 || len(rep[0].Hooks) != 2 {
		t.Fatalf("report %+v", rep)
	}
	for _, f := range rep[0].Files {
		if f.State != stInSync || f.Level != "user" || !strings.HasPrefix(f.Path, "~/") {
			t.Errorf("file report %+v", f)
		}
	}

	// A repo: its existing AGENTS.md gets the block with --yes, the
	// CLAUDE.local.md palaia creates goes into .git/info/exclude.
	w.must("", "repo", "add", filepath.Join(repo, "sub-does-not-matter", ".."), "--yes")
	if got := read(t, filepath.Join(repo, "AGENTS.md")); got != "# Repo rules\n\n"+block("Project text.") {
		t.Errorf("repo AGENTS.md:\n%s", got)
	}
	if got := read(t, filepath.Join(repo, "CLAUDE.local.md")); got != block("Project text.") {
		t.Errorf("CLAUDE.local.md:\n%s", got)
	}
	if got := read(t, filepath.Join(repo, ".git", "info", "exclude")); !strings.HasSuffix(got, "\n/CLAUDE.local.md\n") || strings.Contains(got, "/AGENTS.md") {
		t.Errorf("exclude:\n%s", got)
	}
	last := w.h.AgentsSyncs()
	req := last[len(last)-1]
	if *req.Revision != 7 || len(req.Repos) != 1 || req.Repos[0].Repo != repoKey(repo) || req.Repos[0].Path != repo ||
		!reflect.DeepEqual(req.Repos[0].Remotes, []string{"github.com/byte5ai/palaia"}) || len(req.Repos[0].Slots) != 2 {
		t.Errorf("repo request %+v", req.Repos)
	}

	// remove: every file is as it was, byte for byte, and nothing is left.
	w.must("", "remove")
	diffSnap(t, before, snapshot(t, w.home, w.cfg))
	gone(t, filepath.Join(w.cfg, "agents.json"))
}

func TestInteractiveSetupAsksPerFile(t *testing.T) {
	w := newWorld(t)
	write(t, filepath.Join(w.claude, "CLAUDE.md"), "mine\n")
	w.hubContent(map[string]string{"claude": "palaia text"})
	// Set up Claude Code (yes), in the file (f), with agent text (enter),
	// and do not touch CLAUDE.md (n).
	out := w.must("y\nf\n\nn\n", "setup")
	if !strings.Contains(out, "May palaia add its block to ~/.claude/CLAUDE.md") {
		t.Errorf("no consent question:\n%s", out)
	}
	if got := read(t, filepath.Join(w.claude, "CLAUDE.md")); got != "mine\n" {
		t.Errorf("written without consent:\n%s", got)
	}
	l := w.local()
	if c := l.Apps[appClaude]; c == nil || c.Mode != modeFile || !c.Files {
		t.Errorf("choice %+v", l.Apps[appClaude])
	}
	if f := l.Files[filepath.Join(w.claude, "CLAUDE.md")]; f == nil || f.State != stDeclined || f.Consent != "no" {
		t.Errorf("file %+v", f)
	}
	// File mode: no briefing hook in settings.json.
	if _, err := os.Stat(filepath.Join(w.claude, "settings.json")); !os.IsNotExist(err) {
		t.Errorf("settings.json written in file mode: %v", err)
	}
	if req := w.h.AgentsSyncs()[0]; !req.UserSlots[0].IncludeRules {
		t.Errorf("file mode must ask for the rules in the file: %+v", req.UserSlots)
	}
}

// Rules in the file without agent text: the hub is asked for the rules
// only, so a deselected global or project agent text never reaches a file.
func TestDeselectedAgentTextIsNotWritten(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	repo := makeRepo(t, filepath.Join(w.home, "src", "app"), "git@github.com:o/app.git")
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.UserContent["codex"] = "Global agent text."
		a.UserRules["codex"] = "## palaia rules\n- global rule"
		a.Projects["github.com/o/app"] = fakehub.AgentsProject{ID: "app", Name: "app"}
		a.ProjectContent["app"] = map[string]string{"agents": "Project agent text."}
		a.ProjectRules["app"] = map[string]string{"agents": "## palaia rules\n- project rule"}
	})
	w.must("", "setup", "--app", "codex", "--no-hook", "--no-files", "--yes")
	w.must("", "repo", "add", repo, "--yes")
	if got := read(t, filepath.Join(w.codex, "AGENTS.md")); got != block("## palaia rules\n- global rule") {
		t.Errorf("codex AGENTS.md carries more than the rules:\n%s", got)
	}
	if got := read(t, filepath.Join(repo, "AGENTS.md")); got != block("## palaia rules\n- project rule") {
		t.Errorf("repo AGENTS.md carries more than the rules:\n%s", got)
	}
	req := w.h.AgentsSyncs()[len(w.h.AgentsSyncs())-1]
	slots := append(append([]fakehub.AgentsSlotRequest{}, req.UserSlots...), req.Repos[0].Slots...)
	for _, s := range slots {
		if !s.IncludeRules || s.IncludeText == nil || *s.IncludeText {
			t.Errorf("slot %+v must ask for the rules and not for the text", s)
		}
	}
	// With the agent text chosen, both come.
	w.must("", "setup", "--app", "codex", "--no-hook", "--files", "--yes")
	if got := read(t, filepath.Join(w.codex, "AGENTS.md")); got != block("Global agent text.\n\n## palaia rules\n- global rule") {
		t.Errorf("codex AGENTS.md with text:\n%s", got)
	}
}

func TestSetupWithoutATerminalNeedsExplicitChoices(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.claude, 0o755); err != nil {
		t.Fatal(err)
	}
	for _, args := range [][]string{{"setup"}, {"setup", "--yes"}, {"setup", "--yes", "--hook"}, {"setup", "--hook", "--files"}} {
		code, _, errs := w.run("", args...)
		if code == 0 || !strings.Contains(errs, "--yes") {
			t.Errorf("%v: exit %d %s", args, code, errs)
		}
	}
	if l := w.local(); l != nil {
		t.Errorf("choices saved: %+v", l)
	}
}

func TestStopRemovesEverythingAndSyncRestores(t *testing.T) {
	w := newWorld(t)
	write(t, filepath.Join(w.claude, "CLAUDE.md"), "mine\n")
	write(t, filepath.Join(w.claude, "settings.json"), claudeOwn)
	w.hubContent(map[string]string{"claude": "text"})
	before := snapshot(t, w.home, w.cfg)
	w.must("", "setup", "--hook", "--files", "--yes")
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Hooks = []fakehub.AgentsHook{{ID: "h-1", Name: "fmt", Event: "stop", Command: "true", TimeoutS: 5, Apps: []string{appClaude}, Version: 1}}
	})
	w.must("", "sync")
	w.must("", "approve", "--yes")
	if !strings.Contains(read(t, filepath.Join(w.claude, "settings.json")), "agents hook h-1") {
		t.Fatal("approved hook not written")
	}
	w.h.SetAgents(func(a *fakehub.Agents) { a.Stopped = true })
	out := w.must("", "sync")
	diffSnap(t, before, snapshot(t, w.home, w.cfg))
	if !strings.Contains(out, "stopped") {
		t.Errorf("status after stop does not say so:\n%s", out)
	}
	l := w.local()
	if !l.Stopped || l.Apps[appClaude] == nil {
		t.Errorf("choices not kept: %+v", l)
	}
	// The approvals are gone (SPEC-710): resuming needs a new one.
	if len(l.Approved) != 0 || len(l.Pending) != 0 {
		t.Errorf("approvals kept after a stop: %+v %+v", l.Approved, l.Pending)
	}
	if code, _, _ := w.run("", "hook", "h-1"); code != 0 {
		t.Errorf("hook on a stopped computer: exit %d", code)
	}
	// Resume on the dashboard, then a sync puts it all back.
	w.h.SetAgents(func(a *fakehub.Agents) { a.Stopped = false })
	w.must("", "sync")
	if got := read(t, filepath.Join(w.claude, "CLAUDE.md")); got != "mine\n\n"+block("text") {
		t.Errorf("not restored:\n%s", got)
	}
	s := read(t, filepath.Join(w.claude, "settings.json"))
	if !strings.Contains(s, "agents hook briefing") || strings.Contains(s, "agents hook h-1") {
		t.Errorf("after resuming, the briefing hook must be back and h-1 must wait:\n%s", s)
	}
	if l := w.local(); l.Approved["h-1"] != nil || l.Pending["h-1"] == nil {
		t.Errorf("h-1 does not wait for approval: %+v %+v", l.Approved, l.Pending)
	}
	w.must("", "approve", "--yes")
	if s := read(t, filepath.Join(w.claude, "settings.json")); !strings.Contains(s, "agents hook h-1") {
		t.Errorf("h-1 not written after the new approval:\n%s", s)
	}
}

func TestApprovalGatesHookCommands(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("the commands below are sh")
	}
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(w.home, "ran")
	hook := func(version int, cmd string) {
		w.h.SetAgents(func(a *fakehub.Agents) {
			a.Hooks = []fakehub.AgentsHook{{ID: "h-1", Name: "mark", Event: "post_tool_use", Matcher: "Edit", Command: cmd,
				TimeoutS: 30, Apps: []string{appCodex, appGemini}, Version: version, SHA: "x"}}
		})
	}
	hook(1, "cat > "+marker+"; echo v1 >> "+marker+"; exit 3")
	w.must("", "setup", "--no-hook", "--no-files", "--yes")
	l := w.local()
	if l.Pending["h-1"] == nil || l.Approved["h-1"] != nil {
		t.Fatalf("new hook not waiting: %+v %+v", l.Pending, l.Approved)
	}
	// Not approved: nothing runs, the app goes on, and no entry is written.
	code, _, errs := w.run("", "hook", "h-1")
	if code != 0 || !strings.Contains(errs, "not approved") {
		t.Errorf("unapproved: exit %d %q", code, errs)
	}
	gone(t, marker)
	if hooks, err := os.ReadFile(filepath.Join(w.codex, "hooks.json")); err == nil {
		t.Errorf("an unapproved hook was written:\n%s", hooks)
	}
	rep := w.h.AgentsReports()
	if h := rep[len(rep)-1].Hooks; len(h) != 1 || h[0].State != stWaiting || h[0].PendingVersion == nil || *h[0].PendingVersion != 1 || h[0].ApprovedVersion != nil {
		t.Errorf("report %+v", h)
	}
	// Approving asks; "n" keeps it waiting.
	out := w.must("n\n", "approve")
	if !strings.Contains(out, "cat > "+marker) || !strings.Contains(out, "after a tool is used") || !strings.Contains(out, "Edit") {
		t.Errorf("approve does not show the hook:\n%s", out)
	}
	if w.local().Approved["h-1"] != nil {
		t.Fatal("approved after no")
	}
	w.must("y\n", "approve", "h-1")
	hooksJSON := read(t, filepath.Join(w.codex, "hooks.json"))
	if !strings.Contains(hooksJSON, `"PostToolUse"`) || !strings.Contains(hooksJSON, `"matcher": "Edit"`) || !strings.Contains(hooksJSON, `agents hook h-1 --app codex --sha `) || strings.Contains(hooksJSON, "cat >") {
		t.Errorf("hooks.json:\n%s", hooksJSON)
	}
	// It runs with stdin and the exit code passed through. (The commands
	// need cat; detection is done, so PATH may have the system's programs.)
	t.Setenv("PATH", "/usr/bin:/bin")
	// Each run is Codex running palaia's PostToolUse entry as written now.
	run := func() (int, string) {
		entries := w.entryArgs(filepath.Join(w.codex, "hooks.json"), "PostToolUse")
		if len(entries) != 1 {
			t.Fatalf("PostToolUse entries %v", entries)
		}
		var out strings.Builder
		env := &Env{Stdin: strings.NewReader("input-from-app\n"), Stdout: &out, Stderr: &out, Program: w.program, Now: time.Now, Identity: w.identity}
		return Main(t.Context(), entries[0], env), out.String()
	}
	if code, _ := run(); code != 3 || read(t, marker) != "input-from-app\nv1\n" {
		t.Errorf("approved v1: exit %d, marker %q", code, read(t, marker))
	}
	// A changed version waits; the approved one keeps running.
	hook(2, "echo v2 > "+marker)
	w.must("", "sync", "--quiet")
	if code, _ := run(); code != 3 || !strings.HasSuffix(read(t, marker), "v1\n") {
		t.Errorf("v2 ran before approval: exit %d, marker %q", code, read(t, marker))
	}
	rep = w.h.AgentsReports()
	if h := rep[len(rep)-1].Hooks; len(h) != 1 || h[0].State != stWaiting || *h[0].ApprovedVersion != 1 || *h[0].PendingVersion != 2 {
		t.Errorf("report %+v", h)
	}
	w.must("", "approve", "--yes")
	if code, _ := run(); code != 0 || read(t, marker) != "v2\n" {
		t.Errorf("approved v2: exit %d, marker %q", code, read(t, marker))
	}
	// Moved to an app not set up here: nothing to approve, and the old
	// version stops running in Codex.
	hook(3, "echo v3 > "+marker)
	w.h.SetAgents(func(a *fakehub.Agents) { a.Hooks[0].Apps = []string{appClaude} })
	w.must("", "sync", "--quiet")
	if l := w.local(); l.Approved["h-1"] != nil || l.Pending["h-1"] != nil {
		t.Errorf("a hook for other apps is kept: %+v %+v", l.Approved, l.Pending)
	}
	gone(t, filepath.Join(w.codex, "hooks.json"))
	hook(2, "echo v2 > "+marker)
	w.must("", "sync", "--quiet")
	w.must("", "approve", "--yes")
	// Gone from the hub: gone here, entry and approval.
	w.h.SetAgents(func(a *fakehub.Agents) { a.Hooks = nil })
	w.must("", "sync", "--quiet")
	if w.local().Approved["h-1"] != nil {
		t.Error("approval kept for a removed hook")
	}
	gone(t, filepath.Join(w.codex, "hooks.json"))
	if code, _, _ := w.run("", "hook", "h-1"); code != 0 {
		t.Errorf("removed hook: exit %d", code)
	}
}

// A new version is active only once its event and matcher are in the
// app's hook config: while that config is changed by hand, the old entry
// would start the new command on the old event.
func TestApprovalWaitsUntilTheNewEventIsWritten(t *testing.T) {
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
			a.Hooks = []fakehub.AgentsHook{{ID: "h-1", Name: "mark", Event: event, Command: cmd,
				TimeoutS: 30, Apps: []string{appCodex}, Version: version, SHA: "x"}}
		})
	}
	hook(1, "pre_tool_use", "echo v1 > "+marker)
	w.must("", "setup", "--app", "codex", "--no-hook", "--no-files", "--yes")
	w.must("", "approve", "--yes")
	hooksPath := filepath.Join(w.codex, "hooks.json")
	if got := read(t, hooksPath); !strings.Contains(got, `"PreToolUse"`) {
		t.Fatalf("hooks.json:\n%s", got)
	}
	// The person edits palaia's entry; the next version moves to "stop".
	write(t, hooksPath, strings.Replace(read(t, hooksPath), `"timeout": 30`, `"timeout": 31`, 1))
	hook(2, "stop", "echo v2 > "+marker)
	w.must("", "sync", "--quiet")
	edited := read(t, hooksPath)
	code, out, errs := w.run("", "approve", "--yes")
	if code == 0 || !strings.Contains(out+errs, "~/.codex/hooks.json") {
		t.Errorf("approve with the hook config changed by hand: exit %d\n%s%s", code, out, errs)
	}
	if got := read(t, hooksPath); got != edited {
		t.Errorf("hooks.json changed:\n%s", got)
	}
	l := w.local()
	if a, p := l.Approved["h-1"], l.Pending["h-1"]; a == nil || a.Version != 1 || p == nil || p.Version != 2 {
		t.Fatalf("approved %+v pending %+v", a, p)
	}
	t.Setenv("PATH", "/usr/bin:/bin")
	pre := w.entryArgs(hooksPath, "PreToolUse")
	if len(pre) != 1 {
		t.Fatalf("PreToolUse entries %v", pre)
	}
	if code, _ := w.runEntry(pre[0]); code != 0 || read(t, marker) != "v1\n" {
		t.Errorf("the PreToolUse entry ran another command than version 1: exit %d, %q", code, read(t, marker))
	}
	// Once palaia's entries are back, approving writes "Stop" and activates v2.
	w.must("", "resolve", hooksPath, "--take-palaia")
	w.must("", "approve", "--yes")
	if got := read(t, hooksPath); !strings.Contains(got, `"Stop"`) || strings.Contains(got, `"PreToolUse"`) {
		t.Errorf("hooks.json after approval:\n%s", got)
	}
	if a := w.local().Approved["h-1"]; a == nil || a.Version != 2 {
		t.Errorf("approved %+v", a)
	}
	stop := w.entryArgs(hooksPath, "Stop")
	if len(stop) != 1 {
		t.Fatalf("Stop entries %v", stop)
	}
	if code, _ := w.runEntry(stop[0]); code != 0 || read(t, marker) != "v2\n" {
		t.Errorf("v2: exit %d, %q", code, read(t, marker))
	}
	// The PreToolUse entry the person had edited is gone with palaia's
	// rewrite; had it stayed, it would run nothing now.
	if code, errs := w.runEntry(pre[0]); code != 0 || !strings.Contains(errs, "not run") || read(t, marker) != "v2\n" {
		t.Errorf("the old PreToolUse entry: exit %d %q, %q", code, errs, read(t, marker))
	}
}

// After signing out of one hub and in to another, nothing set up for the
// first one reaches the second: no repo paths, no approvals, no consent to
// write; approved hooks run nothing. remove cleans up, setup starts afresh.
func TestAHubSwitchNeedsANewSetup(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("the hook command below is sh")
	}
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	write(t, filepath.Join(w.codex, "AGENTS.md"), "mine\n")
	repo := makeRepo(t, filepath.Join(w.home, "src", "secret-app"), "git@github.com:o/secret-app.git")
	marker := filepath.Join(w.home, "ran")
	hooks := []fakehub.AgentsHook{{ID: "h-1", Name: "mark", Event: "post_tool_use", Command: "touch " + marker,
		TimeoutS: 5, Apps: []string{appCodex}, Version: 1, SHA: "x"}}
	w.h.SetAgents(func(a *fakehub.Agents) { a.Hooks = hooks; a.UserContent["codex"] = "hub A text" })
	w.must("", "setup", "--app", "codex", "--hook", "--files", "--yes")
	w.must("", "repo", "add", repo, "--yes")
	w.must("", "approve", "--yes")

	b := w.signInTo()
	b.SetAgents(func(a *fakehub.Agents) { a.Hooks = hooks; a.UserContent["codex"] = "hub B text" })
	t.Setenv("PATH", "/usr/bin:/bin")
	for _, args := range [][]string{{"sync"}, {"approve", "--yes"}, {"repo", "add", repo, "--yes"}, {"diff"}} {
		code, out, errs := w.run("", args...)
		if code == 0 || !strings.Contains(errs, "palaia agents remove") || !strings.Contains(errs, "palaia agents setup") {
			t.Errorf("%v after the switch: exit %d\n%s%s", args, code, out, errs)
		}
	}
	if code, _, errs := w.run("", "hook", "h-1"); code != 0 || !strings.Contains(errs, "was not run") {
		t.Errorf("hook after the switch: exit %d %q", code, errs)
	}
	gone(t, marker)
	if code, _, errs := w.run("", "setup", "--app", "codex", "--hook", "--files", "--yes"); code == 0 || !strings.Contains(errs, "palaia agents remove") {
		t.Errorf("setup over another sign-in's state: exit %d %q", code, errs)
	}
	if s, r := b.AgentsSyncs(), b.AgentsReports(); len(s) != 0 || len(r) != 0 {
		t.Fatalf("hub B was told about hub A's setup: syncs %+v reports %+v", s, r)
	}
	if got := read(t, filepath.Join(w.codex, "AGENTS.md")); !strings.Contains(got, "hub A text") {
		t.Errorf("AGENTS.md changed before a new setup:\n%s", got)
	}

	// remove takes out what was put there for hub A, without telling B.
	w.must("", "remove")
	if got := read(t, filepath.Join(w.codex, "AGENTS.md")); got != "mine\n" {
		t.Errorf("AGENTS.md after remove:\n%s", got)
	}
	gone(t, filepath.Join(repo, "AGENTS.md"))
	if r := b.AgentsReports(); len(r) != 0 {
		t.Errorf("remove reported hub A's state to hub B: %+v", r)
	}

	// A new setup for B: asks again, registers no repo, approves nothing.
	if code, _, errs := w.run("", "setup", "--app", "codex", "--hook", "--files"); code == 0 || !strings.Contains(errs, "--yes") {
		t.Errorf("setup without --yes: exit %d %q", code, errs)
	}
	w.must("", "setup", "--app", "codex", "--hook", "--files", "--yes")
	s := b.AgentsSyncs()
	if len(s) != 1 || len(s[0].Repos) != 0 {
		t.Errorf("first sync with hub B %+v", s)
	}
	if l := w.local(); l.Approved["h-1"] != nil || l.Pending["h-1"] == nil {
		t.Errorf("approvals after the new setup: %+v %+v", l.Approved, l.Pending)
	}
	if code, _, _ := w.run("", "hook", "h-1"); code != 0 {
		t.Errorf("hook exit %d", code)
	}
	gone(t, marker)
}

func TestHubHookIDsMustBeSafe(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Hooks = []fakehub.AgentsHook{{ID: "x; touch /tmp/pwned", Event: "stop", Command: "true", TimeoutS: 1, Apps: []string{appCodex}, Version: 1}}
	})
	w.must("", "setup", "--hook", "--no-files", "--yes")
	if len(w.local().Pending) != 0 {
		t.Errorf("an unsafe id was taken: %+v", w.local().Pending)
	}
}

func setupAllApps(t *testing.T, w *world) {
	t.Helper()
	for _, d := range []string{w.claude, w.codex, filepath.Join(w.gemini, "antigravity")} {
		if err := os.MkdirAll(d, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	write(t, filepath.Join(w.gemini, "settings.json"), "{}\n")
}

func TestBriefingOutputPerAppAndOffline(t *testing.T) {
	w := newWorld(t)
	setupAllApps(t, w)
	repo := makeRepo(t, filepath.Join(w.home, "src", "palaia"), "https://github.com/byte5ai/palaia.git")
	w.h.SetAgents(func(a *fakehub.Agents) {
		for _, app := range AppIDs {
			a.Briefing[app] = "## palaia rules\n- Rule for " + app + " <&>"
		}
		a.Projects["github.com/byte5ai/palaia"] = fakehub.AgentsProject{ID: "palaia", Name: "palaia"}
		a.BriefingProject["palaia"] = "\n- Project rule"
	})
	w.must("", "setup", "--hook", "--no-files", "--yes")
	if l := w.local(); len(l.Apps) != 4 {
		t.Fatalf("apps %+v", l.Apps)
	}
	for _, app := range AppIDs {
		stdin := `{"cwd": "` + filepath.ToSlash(repo) + `", "hook_event_name": "SessionStart"}`
		if app == appAntigravity {
			stdin = `{"workspacePaths": ["` + filepath.ToSlash(repo) + `"]}`
		}
		code, out, errs := w.run(stdin, "hook", "briefing", "--app", app)
		if code != 0 || errs != "" {
			t.Fatalf("%s: exit %d %s", app, code, errs)
		}
		want := "## palaia rules\n- Rule for " + app + " <&>\n- Project rule"
		var text string
		if app == appAntigravity {
			var doc struct {
				InjectSteps []struct {
					SystemMessage struct {
						SystemMessage string `json:"systemMessage"`
					} `json:"systemMessage"`
				} `json:"injectSteps"`
			}
			if err := json.Unmarshal([]byte(out), &doc); err != nil || len(doc.InjectSteps) != 1 {
				t.Fatalf("%s output %q", app, out)
			}
			text = doc.InjectSteps[0].SystemMessage.SystemMessage
		} else {
			var doc struct {
				HookSpecificOutput struct {
					HookEventName     string `json:"hookEventName"`
					AdditionalContext string `json:"additionalContext"`
				} `json:"hookSpecificOutput"`
			}
			if err := json.Unmarshal([]byte(out), &doc); err != nil || doc.HookSpecificOutput.HookEventName != "SessionStart" {
				t.Fatalf("%s output %q", app, out)
			}
			text = doc.HookSpecificOutput.AdditionalContext
		}
		if text != want || strings.Contains(out, `\u003c`) {
			t.Errorf("%s briefing %q (raw %q)", app, text, out)
		}
	}
	reqs := w.h.AgentsBriefings()
	if r := reqs[len(reqs)-1]; r.App != appAntigravity || r.Cwd != filepath.ToSlash(repo) || !reflect.DeepEqual(r.Remotes, []string{"github.com/byte5ai/palaia"}) {
		t.Errorf("request %+v", r)
	}

	// Offline: the saved copy, marked with its date.
	w.h.SetAgents(func(a *fakehub.Agents) { a.Down = true })
	code, out, _ := w.run(`{"cwd": "`+filepath.ToSlash(repo)+`"}`, "hook", "briefing", "--app", appCodex)
	if code != 0 || !strings.Contains(out, `(palaia was not reachable; this is the copy from `) || !strings.Contains(out, `Rule for codex`) || !strings.Contains(out, "Project rule") {
		t.Errorf("offline: exit %d %q", code, out)
	}
	// Offline outside any repo, with no copy for "no project": nothing.
	code, out, _ = w.run(`{"cwd": "`+filepath.ToSlash(w.home)+`"}`, "hook", "briefing", "--app", appCodex)
	if code != 0 || out != "" {
		t.Errorf("offline without a copy: exit %d %q", code, out)
	}
	// Not signed in: silent.
	w.h.SetAgents(func(a *fakehub.Agents) { a.Down = false })
	w.offline = true
	if code, out, errs := w.run(`{}`, "hook", "briefing", "--app", appCodex); code != 0 || out != "" || errs != "" {
		t.Errorf("not signed in: exit %d %q %q", code, out, errs)
	}
}

func TestBriefingIsSilentWithoutSetupAndSyncsWhenDue(t *testing.T) {
	w := newWorld(t)
	w.h.SetAgents(func(a *fakehub.Agents) { a.Briefing[appClaude] = "rules" })
	if code, out, errs := w.run(`{"cwd": "/"}`, "hook", "briefing", "--app", appClaude); code != 0 || out != "" || errs != "" {
		t.Errorf("no setup: exit %d %q %q", code, out, errs)
	}
	if code, out, _ := w.run(`{}`, "hook", "briefing", "--app", "nonsense"); code != 0 || out != "" {
		t.Errorf("unknown app: exit %d %q", code, out)
	}
	if err := os.MkdirAll(w.claude, 0o755); err != nil {
		t.Fatal(err)
	}
	w.must("", "setup", "--hook", "--no-files", "--yes")
	n := len(w.h.AgentsSyncs())
	w.now = w.now.Add(5 * time.Minute)
	w.must(`{}`, "hook", "briefing", "--app", appClaude)
	if len(w.h.AgentsSyncs()) != n {
		t.Error("synced although the last sync is recent")
	}
	w.now = w.now.Add(6 * time.Minute)
	out := w.must(`{}`, "hook", "briefing", "--app", appClaude)
	if len(w.h.AgentsSyncs()) != n+1 || !strings.Contains(out, `"additionalContext":"rules"`) {
		t.Errorf("no sync after 11 minutes, or output %q", out)
	}
}

func TestAntigravitySharesFilesWithGeminiAndCodex(t *testing.T) {
	w := newWorld(t)
	setupAllApps(t, w)
	if err := os.RemoveAll(w.codex); err != nil {
		t.Fatal(err)
	}
	if err := os.RemoveAll(w.claude); err != nil {
		t.Fatal(err)
	}
	repo := makeRepo(t, filepath.Join(w.home, "r"), "https://example.com/o/r")
	w.must("", "setup", "--no-hook", "--files", "--yes")
	w.must("", "repo", "add", repo, "--yes")
	req := w.h.AgentsSyncs()[len(w.h.AgentsSyncs())-1]
	if len(req.UserSlots) != 1 || req.UserSlots[0].Slot != slotGemini || !reflect.DeepEqual(req.UserSlots[0].Apps, []string{appAntigravity, appGemini}) || !req.UserSlots[0].IncludeRules {
		t.Errorf("user slots %+v", req.UserSlots)
	}
	if s := req.Repos[0].Slots; len(s) != 1 || s[0].Slot != slotGemini || len(s[0].Apps) != 2 {
		t.Errorf("repo slots %+v", s)
	}
	// With Codex set up too, Antigravity reads AGENTS.md in repos.
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	w.must("", "setup", "--app", "codex", "--no-hook", "--files", "--yes")
	req = w.h.AgentsSyncs()[len(w.h.AgentsSyncs())-1]
	slots := map[string][]string{}
	for _, s := range req.Repos[0].Slots {
		slots[s.Slot] = s.Apps
	}
	if !reflect.DeepEqual(slots, map[string][]string{slotAgents: {appAntigravity, appCodex}, slotGemini: {appGemini}}) {
		t.Errorf("repo slots with codex %v", slots)
	}
}

func TestResolveAndDiff(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	w.hubContent(map[string]string{"codex": "line one\nline two"})
	w.must("", "setup", "--no-hook", "--files", "--yes")
	path := filepath.Join(w.codex, "AGENTS.md")
	write(t, path, strings.Replace(read(t, path), "line two", "my line", 1))
	out := w.must("", "sync")
	if !strings.Contains(out, "changed here") {
		t.Errorf("status after a local edit:\n%s", out)
	}
	out = w.must("", "diff")
	if !strings.Contains(out, "- line two") || !strings.Contains(out, "+ my line") || !strings.Contains(out, "  line one") {
		t.Errorf("diff:\n%s", out)
	}
	w.must("", "resolve", "~/.codex/AGENTS.md", "--keep-mine")
	if f := w.local().Files[path]; f.State != stPaused {
		t.Errorf("state %s", f.State)
	}
	w.hubContent(map[string]string{"codex": "new"})
	w.must("", "sync")
	if strings.Contains(read(t, path), "new") {
		t.Error("a paused file was written")
	}
	w.must("", "resolve", path, "--take-palaia")
	if got := read(t, path); got != block("new") {
		t.Errorf("after take:\n%s", got)
	}
	if code, _, errs := w.run("", "resolve", "~/elsewhere.md", "--take-palaia"); code == 0 || !strings.Contains(errs, "keeps no block") {
		t.Errorf("unknown file: %d %s", code, errs)
	}
}

// Two registered repos with the same folder name: a path names exactly one
// of them, a short name both, and that is refused with the full paths.
func TestResolveTellsReposWithTheSameNameApart(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	first := makeRepo(t, filepath.Join(w.home, "a", "backend"), "git@github.com:o/backend.git")
	second := makeRepo(t, filepath.Join(w.home, "b", "backend"), "git@github.com:o/backend.git")
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Projects["github.com/o/backend"] = fakehub.AgentsProject{ID: "backend", Name: "backend"}
		a.ProjectContent["backend"] = map[string]string{"agents": "Project text."}
	})
	w.must("", "setup", "--app", "codex", "--no-hook", "--files", "--yes")
	w.must("", "repo", "add", first, "--yes")
	w.must("", "repo", "add", second, "--yes")
	firstFile, secondFile := filepath.Join(first, "AGENTS.md"), filepath.Join(second, "AGENTS.md")
	for _, f := range []string{firstFile, secondFile} {
		write(t, f, read(t, f)+"my own line in "+f+"\n")
		write(t, f, strings.Replace(read(t, f), "Project text.", "Edited here.", 1))
	}
	out := w.must("", "sync")
	if !strings.Contains(out, "~/a/backend/AGENTS.md") || !strings.Contains(out, "~/b/backend/AGENTS.md") {
		t.Errorf("status does not tell the two files apart:\n%s", out)
	}
	firstBefore := read(t, firstFile)

	// From b, "backend/AGENTS.md" is the second repo's file.
	t.Chdir(filepath.Join(w.home, "b"))
	w.must("", "resolve", filepath.Join("backend", "AGENTS.md"), "--take-palaia")
	if got := read(t, firstFile); got != firstBefore {
		t.Errorf("the first repo's file was overwritten:\n%s", got)
	}
	if got := read(t, secondFile); !strings.Contains(got, "Project text.") || strings.Contains(got, "Edited here.") {
		t.Errorf("the second repo's file did not get palaia's version:\n%s", got)
	}

	// From the home folder, the short name fits both: refused, with both paths.
	write(t, secondFile, strings.Replace(read(t, secondFile), "Project text.", "Edited again.", 1))
	w.must("", "sync", "--quiet")
	secondBefore := read(t, secondFile)
	t.Chdir(w.home)
	code, _, errs := w.run("", "resolve", "backend/AGENTS.md", "--take-palaia")
	if code == 0 || !strings.Contains(errs, "~/a/backend/AGENTS.md") || !strings.Contains(errs, "~/b/backend/AGENTS.md") {
		t.Errorf("an ambiguous name: exit %d %q", code, errs)
	}
	if read(t, firstFile) != firstBefore || read(t, secondFile) != secondBefore {
		t.Error("a file was written for an ambiguous name")
	}
	// The full paths palaia printed work.
	w.must("", "resolve", "~/a/backend/AGENTS.md", "--keep-mine")
	if f := w.local().Files[firstFile]; f.State != stPaused {
		t.Errorf("first file state %s", f.State)
	}
}

func TestDryRunChangesNothing(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	w.must("", "setup", "--no-hook", "--files", "--yes")
	before := snapshot(t, w.home, "")
	w.hubContent(map[string]string{"codex": "text"})
	out := w.must("", "sync", "--dry-run")
	if !strings.Contains(out, "would create ~/.codex/AGENTS.md") {
		t.Errorf("dry run:\n%s", out)
	}
	diffSnap(t, before, snapshot(t, w.home, ""))
}

func TestRemoveOneAppKeepsTheOthers(t *testing.T) {
	w := newWorld(t)
	setupAllApps(t, w)
	w.hubContent(map[string]string{"claude": "c", "codex": "x", "gemini": "g"})
	w.must("", "setup", "--hook", "--files", "--yes")
	w.must("", "remove", "--app", "codex")
	gone(t, filepath.Join(w.codex, "AGENTS.md"))
	gone(t, filepath.Join(w.codex, "hooks.json"))
	if got := read(t, filepath.Join(w.claude, "CLAUDE.md")); got != block("c") {
		t.Errorf("claude file:\n%s", got)
	}
	l := w.local()
	if l.Apps[appCodex] != nil || l.Apps[appClaude] == nil {
		t.Errorf("apps %+v", l.Apps)
	}
}

// jsonString is s as a JSON string literal, the way palaia writes it into a
// hook config (a Windows path's backslashes come out doubled).
func jsonString(t *testing.T, s string) string {
	t.Helper()
	b, err := json.Marshal(s)
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

// The person's settings.json has a Stop hook already, so palaia's Stop entry
// comes before its SessionStart one in the file.
func TestOwnEventOrderIsNoLocalChange(t *testing.T) {
	w := newWorld(t)
	path := filepath.Join(w.claude, "settings.json")
	write(t, path, `{
  "hooks": {
    "Stop": [{"hooks": [{"type": "command", "command": "~/bin/done.sh"}]}]
  }
}
`)
	hook := func(version int, cmd string) {
		w.h.SetAgents(func(a *fakehub.Agents) {
			a.Hooks = []fakehub.AgentsHook{{ID: "h-1", Name: "end", Event: "stop", Command: cmd, TimeoutS: 5, Apps: []string{appClaude}, Version: version}}
		})
	}
	hook(1, "true")
	w.must("", "setup", "--hook", "--no-files", "--yes")
	w.must("", "approve", "--yes")
	w.must("", "sync")
	if hf := w.local().HookFiles[path]; hf == nil || hf.State != stInSync {
		t.Fatalf("reported as changed without a change: %+v", hf)
	}
	hook(2, "echo 2")
	w.must("", "sync")
	w.must("", "approve", "--yes")
	if hf := w.local().HookFiles[path]; hf == nil || hf.State != stInSync {
		t.Fatalf("after a new version: %+v", hf)
	}
	// A real change is still one.
	write(t, path, strings.Replace(read(t, path), `"timeout": 5`, `"timeout": 6`, 1))
	w.must("", "sync")
	if hf := w.local().HookFiles[path]; hf == nil || hf.State != stChanged {
		t.Errorf("a local change is not reported: %+v", hf)
	}
}

func TestApproveTheSameHookTwice(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Hooks = []fakehub.AgentsHook{{ID: "h-1", Name: "one", Event: "stop", Command: "true", TimeoutS: 5, Apps: []string{appCodex}, Version: 1}}
	})
	w.must("", "setup", "--no-hook", "--no-files", "--yes")
	if out := w.must("", "approve", "h-1", "h-1", "--yes"); !strings.Contains(out, "1 hook(s) approved") {
		t.Errorf("approve h-1 h-1:\n%s", out)
	}
	if l := w.local(); l.Approved["h-1"] == nil || l.Pending["h-1"] != nil {
		t.Errorf("approved %+v pending %+v", l.Approved, l.Pending)
	}
}

// A hook config palaia cannot write: neither the commands nor the hub are
// told that its hooks are in place.
func TestHookWriteErrorsAreReported(t *testing.T) {
	if runtime.GOOS == "windows" || os.Getuid() == 0 {
		t.Skip("needs a folder this user cannot write to")
	}
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Hooks = []fakehub.AgentsHook{{ID: "h-1", Name: "one", Event: "stop", Command: "true", TimeoutS: 5, Apps: []string{appCodex}, Version: 1}}
	})
	readOnly := func(on bool) {
		if err := os.Chmod(w.codex, map[bool]os.FileMode{true: 0o555, false: 0o755}[on]); err != nil {
			t.Fatal(err)
		}
	}
	states := func() map[string]string {
		reps := w.h.AgentsReports()
		out := map[string]string{}
		for _, h := range reps[len(reps)-1].Hooks {
			out[h.ID] = h.State
			if h.State == stError && h.Detail == "" {
				t.Errorf("no reason given for %s", h.ID)
			}
		}
		return out
	}
	readOnly(true)
	t.Cleanup(func() { readOnly(false) })
	code, out, errs := w.run("", "setup", "--hook", "--no-files", "--yes")
	if code == 0 || !strings.Contains(errs, "~/.codex/hooks.json") || strings.Contains(out, "trust") {
		t.Errorf("setup: exit %d\n%s%s", code, out, errs)
	}
	if st := states(); st["briefing"] != stError || st["h-1"] != stError {
		t.Errorf("reported %v", st)
	}
	if code, out, errs := w.run("", "approve", "--yes"); code == 0 || strings.Contains(out, "approved and written") || !strings.Contains(errs, "keep waiting") {
		t.Errorf("approve: exit %d\n%s%s", code, out, errs)
	}
	if code, _, errs := w.run("", "sync", "--quiet"); code == 0 || !strings.Contains(errs, "~/.codex/hooks.json") {
		t.Errorf("sync: exit %d %s", code, errs)
	}
	readOnly(false)
	w.must("", "sync")
	w.must("", "approve", "--yes")
	if st := states(); st["briefing"] != stApproved || st["h-1"] != stApproved {
		t.Errorf("reported after the fix %v", st)
	}
}

func TestSyncReadsTheRemotesAgain(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	repo := makeRepo(t, filepath.Join(w.home, "r"), "https://github.com/o/one")
	w.h.SetAgents(func(a *fakehub.Agents) {
		for _, p := range []string{"one", "two"} {
			a.Projects["github.com/o/"+p] = fakehub.AgentsProject{ID: p, Name: p}
			a.ProjectContent[p] = map[string]string{"agents": "Project " + p}
		}
	})
	w.must("", "setup", "--no-hook", "--files", "--yes")
	w.must("", "repo", "add", repo, "--yes")
	config := filepath.Join(repo, ".git", "config")
	write(t, config, strings.Replace(read(t, config), "o/one", "o/two", 1))
	if out := w.must("", "diff"); !strings.Contains(out, "Project two") {
		t.Errorf("diff compares with the old project:\n%s", out)
	}
	if out := w.must("", "sync", "--dry-run"); !strings.Contains(out, "would update") {
		t.Errorf("dry run:\n%s", out)
	}
	w.must("", "sync")
	if got := read(t, filepath.Join(repo, "AGENTS.md")); got != block("Project two") {
		t.Errorf("AGENTS.md:\n%s", got)
	}
	if r := w.local().repo(repo); !reflect.DeepEqual(r.Remotes, []string{"github.com/o/two"}) {
		t.Errorf("stored remotes %v", r.Remotes)
	}
	// A repo that cannot be read now keeps its project.
	if err := os.Rename(config, config+".away"); err != nil {
		t.Fatal(err)
	}
	w.must("", "sync")
	if got := read(t, filepath.Join(repo, "AGENTS.md")); got != block("Project two") {
		t.Errorf("AGENTS.md with an unreadable config:\n%s", got)
	}
}

func TestSharedExcludeStaysForTheOtherWorktree(t *testing.T) {
	for _, first := range []string{"main", "wt"} {
		t.Run(first+" removed first", func(t *testing.T) {
			w := newWorld(t)
			if err := os.MkdirAll(w.codex, 0o755); err != nil {
				t.Fatal(err)
			}
			dirs := map[string]string{"main": makeRepo(t, filepath.Join(w.home, "main"), "https://github.com/o/r"), "wt": filepath.Join(w.home, "wt")}
			makeWorktree(t, dirs["main"], dirs["wt"])
			exclude := filepath.Join(dirs["main"], ".git", "info", "exclude")
			before := read(t, exclude)
			w.h.SetAgents(func(a *fakehub.Agents) {
				a.Projects["github.com/o/r"] = fakehub.AgentsProject{ID: "r", Name: "r"}
				a.ProjectContent["r"] = map[string]string{"agents": "text"}
			})
			w.must("", "setup", "--no-hook", "--files", "--yes")
			w.must("", "repo", "add", dirs["main"], "--yes")
			w.must("", "repo", "add", dirs["wt"], "--yes")
			second := map[string]string{"main": "wt", "wt": "main"}[first]
			w.must("", "repo", "remove", dirs[first])
			if got := read(t, exclude); got != before+"/AGENTS.md\n" {
				t.Errorf("the line %s still needs is gone:\n%s", second, got)
			}
			w.must("", "repo", "remove", dirs[second])
			if got := read(t, exclude); got != before {
				t.Errorf("left behind:\n%s", got)
			}
		})
	}
}

func TestOfflineBriefingKeepsFoldersOfOneRepoApart(t *testing.T) {
	w := newWorld(t)
	if err := os.MkdirAll(w.codex, 0o755); err != nil {
		t.Fatal(err)
	}
	repo := makeRepo(t, filepath.Join(w.home, "mono"), "https://github.com/o/mono")
	a, b, c := filepath.Join(repo, "a"), filepath.Join(repo, "b"), filepath.Join(repo, "c")
	for _, dir := range []string{a, b, c} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	w.h.SetAgents(func(ag *fakehub.Agents) {
		ag.Briefing[appCodex] = "general"
		ag.Folders = map[string]fakehub.AgentsProject{filepath.ToSlash(a): {ID: "pa", Name: "A"}, filepath.ToSlash(b): {ID: "pb", Name: "B"}}
		ag.BriefingProject["pa"], ag.BriefingProject["pb"] = "; rules of A", "; rules of B"
	})
	w.must("", "setup", "--hook", "--no-files", "--yes")
	start := func(dir string) string {
		return w.must(`{"cwd": "`+filepath.ToSlash(dir)+`"}`, "hook", "briefing", "--app", appCodex)
	}
	start(a)
	start(b)
	w.h.SetAgents(func(ag *fakehub.Agents) { ag.Down = true })
	if out := start(a); !strings.Contains(out, "rules of A") || strings.Contains(out, "rules of B") {
		t.Errorf("offline in a: %s", out)
	}
	if out := start(b); !strings.Contains(out, "rules of B") || strings.Contains(out, "rules of A") {
		t.Errorf("offline in b: %s", out)
	}
	// A folder the hub was never asked about gets no project's rules.
	if out := start(c); strings.Contains(out, "rules of") {
		t.Errorf("offline in c: %s", out)
	}
	// Nor does a known one whose remotes are others now.
	config := filepath.Join(repo, ".git", "config")
	write(t, config, strings.Replace(read(t, config), "o/mono", "o/other", 1))
	if out := start(a); strings.Contains(out, "rules of") {
		t.Errorf("offline in a after its remote changed: %s", out)
	}
}

func TestRememberedFoldersAreBounded(t *testing.T) {
	l := newLocal()
	at := time.Date(2026, 12, 24, 0, 0, 0, 0, time.UTC)
	for i := range maxFolders + 1 {
		l.rememberFolder(filepath.Join("/w", strconv.Itoa(i)), "p", nil, at.Add(time.Duration(i)*time.Minute))
	}
	if len(l.FolderProjects) != maxFolders || l.folderProject("/w/0", nil) != "" || l.folderProject("/w/1", nil) != "p" {
		t.Errorf("%d folders kept, oldest %q", len(l.FolderProjects), l.folderProject("/w/0", nil))
	}
}

// 50 repos with three files of 8,000 characters each: more than 1 MiB.
func TestSyncOfManyRepos(t *testing.T) {
	w := newWorld(t)
	setupAllApps(t, w)
	text := strings.Repeat("ä", 7999) + "."
	w.h.SetAgents(func(a *fakehub.Agents) {
		a.Projects["github.com/o/r"] = fakehub.AgentsProject{ID: "r", Name: "r"}
		a.ProjectContent["r"] = map[string]string{slotAgents: text, slotGemini: text, slotClaudeLocal: text}
	})
	w.must("", "setup", "--hook", "--files", "--yes")
	l := w.local()
	var last string
	for i := range 50 {
		last = makeRepo(t, filepath.Join(w.home, "r"+strconv.Itoa(i)), "https://github.com/o/r")
		l.Repos = append(l.Repos, Repo{Path: last, Key: repoKey(last), Remotes: []string{"github.com/o/r"}})
	}
	if err := l.save(); err != nil {
		t.Fatal(err)
	}
	w.must("", "sync", "--quiet")
	if got := read(t, filepath.Join(last, "GEMINI.md")); got != block(text) {
		t.Errorf("GEMINI.md has %d bytes", len(got))
	}
}
