//go:build e2e

package e2e

import (
	"bytes"
	"encoding/json"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
)

// Agent rules end to end (SPEC-710): the owner sets rules, an agent text and
// a hook in the hub; `palaia agents` on a computer writes palaia's block and
// hook entries, delivers the briefing, waits for the hook's approval,
// reports a hand edit, obeys a stop from the dashboard and removes
// everything again. Each device has a HOME of its own; no real AI app is
// ever run, their config folders only exist.

const (
	e2eRemote     = "github.com/e2e-owner/e2e-repo"
	e2eGlobalText = "Global agent text from the e2e owner."
	e2eRule       = "Commit messages are in English (e2e general rule)."
	e2eCodexRule  = "Run the linter before every commit (e2e Codex project rule)."
	e2eHookCmd    = "echo e2e-hook-ran"
)

// agentsOwner is what the owner does on the dashboard, per hub lane.
type agentsOwner interface {
	// seed creates the project, the two rules, the global agent text and
	// the hook, and returns the hook's id.
	seed(t *testing.T) string
	agentDeviceID(t *testing.T) string
	// fileState is the state the device last reported for a file.
	fileState(t *testing.T, deviceID, path string) string
	stop(t *testing.T, deviceID string)
}

// --- the real hub: the owner's REST calls ---

func (h *realHub) seed(t *testing.T) string {
	h.api(t, "POST", "/api/agent-rules/projects", map[string]any{"id": "e2e", "name": "E2E project", "remotes": []string{e2eRemote}}, 200)
	h.api(t, "POST", "/api/agent-rules/rules", map[string]any{"text": e2eRule}, 200)
	h.api(t, "POST", "/api/agent-rules/rules", map[string]any{"text": e2eCodexRule, "project": "e2e", "apps": []string{"codex"}}, 200)
	h.api(t, "PUT", "/api/agent-rules/texts/global", map[string]any{"body": e2eGlobalText}, 200)
	out := h.api(t, "POST", "/api/agent-rules/hooks", map[string]any{
		"name": "e2e-hook", "event": "post_tool_use", "matcher": "Edit|Write", "command": e2eHookCmd,
		"timeout_s": 20, "apps": []string{"codex"},
	}, 200)
	var hook struct{ ID string }
	if err := json.Unmarshal(out, &hook); err != nil || hook.ID == "" {
		t.Fatalf("hook answer %s (%v)", out, err)
	}
	return hook.ID
}

type agentDevice struct {
	ID     string
	Name   string
	Report *struct {
		Files []struct{ Path, State string }
	}
}

func (h *realHub) agentDevices(t *testing.T) []agentDevice {
	var out []agentDevice
	if err := json.Unmarshal(h.api(t, "GET", "/api/agent-rules/devices", nil, 200), &out); err != nil {
		t.Fatal(err)
	}
	return out
}

func (h *realHub) agentDeviceID(t *testing.T) string {
	devs := h.agentDevices(t)
	if len(devs) != 1 {
		t.Fatalf("devices %+v", devs)
	}
	return devs[0].ID
}

func (h *realHub) fileState(t *testing.T, id, path string) string {
	for _, d := range h.agentDevices(t) {
		if d.ID != id || d.Report == nil {
			continue
		}
		for _, f := range d.Report.Files {
			if f.Path == path {
				return f.State
			}
		}
	}
	return ""
}

func (h *realHub) stop(t *testing.T, id string) {
	h.api(t, "POST", "/api/agent-rules/devices/"+id+"/stop", nil, 200)
}

// --- the fake hub: the same outcome set directly ---

func (f fakeHub) seed(t *testing.T) string {
	f.SetAgents(func(a *fakehub.Agents) {
		a.Revision = 3
		a.UserContent["codex"] = e2eGlobalText
		a.UserContent["claude"] = e2eGlobalText
		a.Projects[e2eRemote] = fakehub.AgentsProject{ID: "e2e", Name: "E2E project"}
		a.Briefing["codex"] = "## palaia rules\n### Always\n- " + e2eRule
		a.BriefingProject["e2e"] = "\n### For Codex in project E2E project\n- " + e2eCodexRule
		a.Hooks = []fakehub.AgentsHook{{ID: "h-e2e", Name: "e2e-hook", Event: "post_tool_use", Matcher: "Edit|Write",
			Command: e2eHookCmd, TimeoutS: 20, Apps: []string{"codex"}, Version: 1, SHA: "e2e"}}
	})
	return "h-e2e"
}

func (f fakeHub) agentDeviceID(*testing.T) string { return "" }

func (f fakeHub) fileState(t *testing.T, _ string, path string) string {
	reps := f.AgentsReports()
	if len(reps) == 0 {
		return ""
	}
	for _, file := range reps[len(reps)-1].Files {
		if file.Path == path {
			return file.State
		}
	}
	return ""
}

func (f fakeHub) stop(*testing.T, string) { f.SetAgents(func(a *fakehub.Agents) { a.Stopped = true }) }

// --- the device ---

func (d *device) agents(t *testing.T, stdin string, args ...string) result {
	t.Helper()
	c := d.cmd(append([]string{"agents"}, args...)...)
	// The apps' folders are under the device's own home on every OS: on
	// Windows that is USERPROFILE, not HOME (os.UserHomeDir).
	c.Env = append(c.Env, "USERPROFILE="+d.home)
	c.Stdin = strings.NewReader(stdin)
	var o, e bytes.Buffer
	c.Stdout, c.Stderr = &o, &e
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- c.Wait() }()
	select {
	case <-done:
	case <-time.After(60 * time.Second):
		_ = c.Process.Kill()
		t.Fatalf("palaia agents %v hung:\n%s\n%s", args, o.String(), e.String())
	}
	return result{c.ProcessState.ExitCode(), o.String(), e.String()}
}

func (d *device) mustAgents(t *testing.T, stdin string, args ...string) string {
	t.Helper()
	r := d.agents(t, stdin, args...)
	if r.code != 0 {
		t.Fatalf("palaia agents %v: exit %d\n%s\n%s", args, r.code, r.stdout, r.stderr)
	}
	return r.stdout + r.stderr
}

// entryArgs are the `palaia agents …` arguments of palaia's entry for hook
// id under event in a Codex hooks.json, as Codex passes them.
func entryArgs(t *testing.T, path, event, id string) []string {
	t.Helper()
	var cfg struct {
		Hooks map[string][]struct {
			Hooks []struct {
				Command string `json:"command"`
			} `json:"hooks"`
		} `json:"hooks"`
	}
	if err := json.Unmarshal([]byte(mustRead(t, path)), &cfg); err != nil {
		t.Fatalf("%s: %v", path, err)
	}
	for _, g := range cfg.Hooks[event] {
		for _, h := range g.Hooks {
			if _, rest, ok := strings.Cut(h.Command, `" agents `); ok && strings.HasPrefix(rest, "hook "+id+" ") {
				return strings.Fields(rest)
			}
		}
	}
	t.Fatalf("no palaia entry for hook %s under %s in %s", id, event, path)
	return nil
}

func mustRead(t *testing.T, path string) string {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return string(raw)
}

func absent(t *testing.T, path string) {
	t.Helper()
	if _, err := os.Lstat(path); !os.IsNotExist(err) {
		t.Errorf("%s is still there (%v)", path, err)
	}
}

func TestAgentRules(t *testing.T) {
	pki := newTestCA(t)
	rootsFile := filepath.Join(t.TempDir(), "roots.pem")
	if err := os.WriteFile(rootsFile, pki.pem, 0o644); err != nil {
		t.Fatal(err)
	}
	api, _ := fakeAPI(t, pki, boundHost)
	hub := startHub(t, api.Listener.Addr().String(), pki.pem)
	owner, ok := hub.(agentsOwner)
	if !ok {
		t.Fatalf("%T cannot act as the owner of agent rules", hub)
	}
	hookID := owner.seed(t)

	d := newDevice(t, rootsFile)
	codex, claude := filepath.Join(d.home, ".codex"), filepath.Join(d.home, ".claude")
	for _, dir := range []string{codex, claude} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	// A repo whose origin is the project's remote, written without git.
	repo := filepath.Join(d.home, "src", "e2e-repo")
	for name, content := range map[string]string{
		"HEAD":   "ref: refs/heads/main\n",
		"config": "[core]\n\tbare = false\n[remote \"origin\"]\n\turl = git@GitHub.com:e2e-owner/e2e-repo.git\n",
	} {
		if err := os.MkdirAll(filepath.Join(repo, ".git"), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(repo, ".git", name), []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	d.signin(t, hub)
	id := owner.agentDeviceID(t)

	// Setup without a terminal: explicit choices only.
	if r := d.agents(t, "", "setup", "--app", "codex"); r.code == 0 {
		t.Errorf("setup without --yes and choices succeeded:\n%s", r.stdout)
	}
	out := d.mustAgents(t, "", "setup", "--app", "codex", "--app", "claude-code-cli", "--hook", "--files", "--yes")
	if !strings.Contains(out, "/hooks") {
		t.Errorf("setup does not mention trusting the hook in Codex:\n%s", out)
	}
	agentsMD := filepath.Join(codex, "AGENTS.md")
	if got := mustRead(t, agentsMD); !strings.HasPrefix(got, "<!-- palaia:begin") || !strings.Contains(got, e2eGlobalText) || !strings.HasSuffix(got, "<!-- palaia:end -->\n") {
		t.Errorf("~/.codex/AGENTS.md:\n%s", got)
	}
	if got := mustRead(t, filepath.Join(claude, "CLAUDE.md")); !strings.Contains(got, e2eGlobalText) {
		t.Errorf("~/.claude/CLAUDE.md:\n%s", got)
	}
	hooksJSON := filepath.Join(codex, "hooks.json")
	hooks := mustRead(t, hooksJSON)
	if !strings.Contains(hooks, `agents hook briefing --app codex"`) || !strings.Contains(hooks, `"SessionStart"`) {
		t.Errorf("hooks.json lacks the briefing hook:\n%s", hooks)
	}
	// The owner's hook waits for approval on this computer.
	if strings.Contains(hooks, hookID) || strings.Contains(hooks, e2eHookCmd) {
		t.Errorf("the hook was written before its approval:\n%s", hooks)
	}
	if r := d.agents(t, "", "hook", hookID); r.code != 0 || strings.Contains(r.stdout, "e2e-hook-ran") || !strings.Contains(r.stderr, "not approved") {
		t.Errorf("unapproved hook: %+v", r)
	}

	// The session-start briefing in the repo: both rules.
	r := d.agents(t, `{"cwd": "`+filepath.ToSlash(repo)+`", "hook_event_name": "SessionStart"}`, "hook", "briefing", "--app", "codex")
	if r.code != 0 {
		t.Fatalf("briefing: %+v", r)
	}
	var brief struct {
		HookSpecificOutput struct {
			HookEventName     string `json:"hookEventName"`
			AdditionalContext string `json:"additionalContext"`
		} `json:"hookSpecificOutput"`
	}
	if err := json.Unmarshal([]byte(r.stdout), &brief); err != nil || brief.HookSpecificOutput.HookEventName != "SessionStart" {
		t.Fatalf("briefing output %q (%v)", r.stdout, err)
	}
	if ctx := brief.HookSpecificOutput.AdditionalContext; !strings.Contains(ctx, e2eRule) || !strings.Contains(ctx, e2eCodexRule) {
		t.Errorf("briefing lacks a rule:\n%s", ctx)
	}

	// Approving writes the hook entry; the approved command runs.
	out = d.mustAgents(t, "", "approve", "--yes")
	if !strings.Contains(out, e2eHookCmd) {
		t.Errorf("approve does not show the command:\n%s", out)
	}
	if hooks := mustRead(t, hooksJSON); !strings.Contains(hooks, `agents hook `+hookID+` --app codex --sha `) || !strings.Contains(hooks, `"PostToolUse"`) {
		t.Errorf("approved hook not written:\n%s", hooks)
	}
	entry := entryArgs(t, hooksJSON, "PostToolUse", hookID)
	if r := d.agents(t, "{}", entry...); r.code != 0 || !strings.Contains(r.stdout, "e2e-hook-ran") {
		t.Errorf("approved hook: %+v", r)
	}

	// A hand edit inside the block stays and is reported to the owner.
	edited := strings.Replace(mustRead(t, agentsMD), e2eGlobalText, "My own words inside palaia's block.", 1)
	if err := os.WriteFile(agentsMD, []byte(edited), 0o644); err != nil {
		t.Fatal(err)
	}
	d.mustAgents(t, "", "sync")
	if got := mustRead(t, agentsMD); got != edited {
		t.Errorf("the hand edit was overwritten:\n%s", got)
	}
	if st := owner.fileState(t, id, "~/.codex/AGENTS.md"); st != "changed" {
		t.Errorf("the owner sees ~/.codex/AGENTS.md as %q, want changed", st)
	}

	// Stop on this computer: the next sync takes out palaia's unchanged
	// blocks and its hook entries; the changed block stays, reported.
	owner.stop(t, id)
	d.mustAgents(t, "", "sync")
	absent(t, filepath.Join(claude, "CLAUDE.md"))
	absent(t, filepath.Join(claude, "settings.json"))
	absent(t, hooksJSON)
	if got := mustRead(t, agentsMD); got != edited {
		t.Errorf("the changed block was touched by the stop:\n%s", got)
	}
	if r := d.agents(t, "{}", "hook", "briefing", "--app", "codex"); r.code != 0 || r.stdout != "" {
		t.Errorf("briefing on a stopped computer: %+v", r)
	}

	// remove: no palaia block or hook entry is left anywhere in HOME.
	d.mustAgents(t, "", "remove")
	err := filepath.WalkDir(d.home, func(path string, e fs.DirEntry, err error) error {
		if err != nil || e.IsDir() {
			return err
		}
		if path == filepath.Join(d.cfg, "agents.json") {
			t.Errorf("agents.json is left")
		}
		if strings.HasPrefix(path, d.cfg) {
			return nil
		}
		raw, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		if bytes.Contains(raw, []byte("palaia:begin")) || bytes.Contains(raw, []byte(" agents hook ")) {
			t.Errorf("%s still holds something of palaia's:\n%s", path, raw)
		}
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	absent(t, agentsMD)
}
