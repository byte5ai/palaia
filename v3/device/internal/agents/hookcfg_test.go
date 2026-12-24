package agents

import (
	"encoding/json"
	"strings"
	"testing"
)

const prog = "/opt/palaia/bin/palaia"

func specFor(app, id, event, matcher string, timeout int) hookSpec {
	return hookSpec{id: id, event: event, matcher: matcher, command: hookCommand(prog, id), timeout: timeout}
}

// A Claude Code settings.json with the person's own settings and hooks.
const claudeSettings = `{
    "model": "opus",
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "Bash",
                "hooks": [ { "type": "command", "command": "~/bin/guard.sh" } ]
            }
        ]
    },
    "env": {"A": "1"}
}
`

func TestClaudeHooksKeepTheFileAndComeOutByteForByte(t *testing.T) {
	ed := hookEditor{app: appClaude, programs: []string{prog}}
	specs := []hookSpec{
		{id: "briefing", event: "SessionStart", matcher: "startup|resume|clear|compact", command: hookCommand(prog, "briefing --app claude-code-cli"), timeout: 10},
		specFor(appClaude, "h-fmt", "PostToolUse", "Edit|Write", 30),
		specFor(appClaude, "h-guard", "PreToolUse", "Bash", 5),
	}
	out, addedKey, err := ed.add(claudeSettings, specs)
	if err != nil || addedKey {
		t.Fatalf("add: %v, addedKey %v", err, addedKey)
	}
	var doc struct {
		Model string
		Hooks map[string][]struct {
			Matcher string
			Hooks   []map[string]any
		}
		Env map[string]string
	}
	if err := json.Unmarshal([]byte(out), &doc); err != nil {
		t.Fatalf("invalid JSON:\n%s", out)
	}
	if doc.Model != "opus" || doc.Env["A"] != "1" {
		t.Errorf("foreign settings lost:\n%s", out)
	}
	pre := doc.Hooks["PreToolUse"]
	if len(pre) != 2 || pre[0].Hooks[0]["command"] != "~/bin/guard.sh" || pre[1].Hooks[0]["command"] != `"`+prog+`" agents hook h-guard` {
		t.Errorf("PreToolUse: person's group must stay first, palaia's after it:\n%s", out)
	}
	ss := doc.Hooks["SessionStart"]
	if len(ss) != 1 || ss[0].Matcher != "startup|resume|clear|compact" || ss[0].Hooks[0]["type"] != "command" || ss[0].Hooks[0]["timeout"] != float64(10) {
		t.Errorf("SessionStart entry:\n%s", out)
	}
	// Key order of the person's file is kept: model, hooks, env.
	if strings.Index(out, `"model"`) > strings.Index(out, `"hooks"`) || strings.Index(out, `"hooks"`) > strings.Index(out, `"env"`) {
		t.Errorf("key order changed:\n%s", out)
	}
	// Indentation follows the file (4 spaces).
	if !strings.Contains(out, "\n        \"SessionStart\": [\n            {\n                \"matcher\"") {
		t.Errorf("indentation:\n%s", out)
	}
	sha, _ := ed.ownedSHA(out)
	if sha == "" {
		t.Fatal("palaia's entries not found")
	}
	back, err := ed.strip(out, false)
	if err != nil {
		t.Fatal(err)
	}
	if back != claudeSettings {
		t.Errorf("not byte for byte after removal:\n%s", back)
	}
}

func TestHookEntriesOfOthersAreNeverTaken(t *testing.T) {
	ed := hookEditor{app: appClaude, programs: []string{prog}}
	// Commands that only look like palaia's.
	text := `{"hooks": {"Stop": [{"hooks": [
  {"type": "command", "command": "palaia agents hook x"},
  {"type": "command", "command": "\"/other/palaia\" agents hook x"},
  {"type": "command", "command": "echo \"` + prog + `\" agents hook x"}
]}]}}`
	if sha, _ := ed.ownedSHA(text); sha != "" {
		t.Errorf("foreign entries counted as palaia's")
	}
	if back, _ := ed.strip(text, true); back != text {
		t.Errorf("foreign entries changed:\n%s", back)
	}
	// A group with an extra key of the person's keeps it when palaia's
	// handler goes.
	mixed := `{"hooks": {"Stop": [{"matcher": "", "note": "mine", "hooks": [{"type": "command", "command": "\"` + prog + `\" agents hook h-1"}]}]}}`
	back, _ := ed.strip(mixed, true)
	if back != `{"hooks": {"Stop": [{"matcher": "", "note": "mine", "hooks": []}]}}` {
		t.Errorf("mixed group:\n%s", back)
	}
}

func TestCodexHooksFileIsCreatedAndDeleted(t *testing.T) {
	ed := hookEditor{app: appCodex, programs: []string{prog}}
	out, addedKey, err := ed.add("{}\n", []hookSpec{specFor(appCodex, "briefing", "SessionStart", "startup|resume|clear|compact", 10)})
	if err != nil || !addedKey {
		t.Fatalf("%v %v", err, addedKey)
	}
	want := `{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "startup|resume|clear|compact",
        "hooks": [
          {
            "type": "command",
            "command": "\"` + prog + `\" agents hook briefing",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
`
	if out != want {
		t.Fatalf("codex hooks.json:\n%s\nwant\n%s", out, want)
	}
	back, _ := ed.strip(out, true)
	if back != "{}\n" || !emptyObject(back) {
		t.Errorf("after removal: %q", back)
	}
}

func TestGeminiHandlersHaveANameAndMilliseconds(t *testing.T) {
	w := newWorld(t)
	e := &engine{l: newLocal(), p: places{home: w.home, geminiDir: w.gemini}, program: prog}
	e.l.Apps[appGemini] = &AppChoice{Mode: modeHook, Files: true}
	e.l.Approved["h-1"] = &HookVersion{ID: "h-1", Event: "post_tool_use", Matcher: "write_file", Command: "fmt", TimeoutS: 30, Apps: []string{appGemini}, Version: 1}
	e.l.Approved["h-2"] = &HookVersion{ID: "h-2", Event: "user_prompt", Command: "log", TimeoutS: 2, Apps: []string{appGemini}, Version: 1}
	specs, unsupported := e.desiredHooks(appGemini)
	if len(unsupported) != 0 || len(specs) != 3 {
		t.Fatalf("specs %+v unsupported %v", specs, unsupported)
	}
	ed := hookEditor{app: appGemini, programs: []string{prog}}
	out, _, err := ed.add(`{"theme": "dark"}`, specs)
	if err != nil {
		t.Fatal(err)
	}
	var doc struct {
		Theme string
		Hooks map[string][]struct {
			Matcher string
			Hooks   []struct {
				Name, Type, Command string
				Timeout             int
			}
		}
	}
	if err := json.Unmarshal([]byte(out), &doc); err != nil {
		t.Fatal(err)
	}
	ss := doc.Hooks["SessionStart"][0]
	if ss.Matcher != "startup|resume|clear" || ss.Hooks[0].Name != "palaia-briefing" || ss.Hooks[0].Timeout != 10000 {
		t.Errorf("SessionStart: %+v", ss)
	}
	at := doc.Hooks["AfterTool"][0]
	if at.Matcher != "write_file" || at.Hooks[0].Name != "palaia-h-1" || at.Hooks[0].Timeout != 30000 || at.Hooks[0].Command != `"`+prog+`" agents hook h-1 --app gemini-cli --sha `+e.l.Approved["h-1"].entrySHA(appGemini) {
		t.Errorf("AfterTool: %+v", at)
	}
	if ba := doc.Hooks["BeforeAgent"]; len(ba) != 1 || ba[0].Matcher != "" || strings.Contains(out, `"matcher": ""`) {
		t.Errorf("BeforeAgent (no matcher written): %+v\n%s", ba, out)
	}
	// Gemini entries are palaia's only with the name too.
	noName := strings.ReplaceAll(out, `"name": "palaia-`, `"name": "mine-`)
	if sha, _ := ed.ownedSHA(noName); sha != "" {
		t.Errorf("an entry without palaia's name counted as palaia's")
	}
	back, _ := ed.strip(out, true)
	if back != `{"theme": "dark"}` {
		t.Errorf("after removal: %q", back)
	}
}

func TestAntigravityHooksAreKeyedByName(t *testing.T) {
	ed := hookEditor{app: appAntigravity, programs: []string{prog}}
	orig := "{\n  \"my-hook\": {\"Stop\": [{\"type\": \"command\", \"command\": \"say done\"}]}\n}\n"
	specs := []hookSpec{
		{id: "briefing", event: "SessionStart", command: hookCommand(prog, "briefing --app antigravity"), timeout: 10},
		specFor(appAntigravity, "h-1", "PostToolUse", "edit_file", 30),
	}
	out, _, err := ed.add(orig, specs)
	if err != nil {
		t.Fatal(err)
	}
	var doc map[string]map[string][]map[string]any
	if err := json.Unmarshal([]byte(out), &doc); err != nil {
		t.Fatalf("%v\n%s", err, out)
	}
	b := doc["palaia-briefing"]["SessionStart"]
	if len(b) != 1 || b[0]["type"] != "command" || b[0]["command"] != hookCommand(prog, "briefing --app antigravity") || b[0]["timeout"] != float64(10) {
		t.Errorf("briefing: %v\n%s", b, out)
	}
	p := doc["palaia-h-1"]["PostToolUse"]
	if len(p) != 1 || p[0]["matcher"] != "edit_file" {
		t.Errorf("tool hook: %v\n%s", p, out)
	}
	if doc["my-hook"] == nil {
		t.Error("the person's hook is gone")
	}
	back, _ := ed.strip(out, false)
	if back != orig {
		t.Errorf("after removal:\n%q", back)
	}
}

func TestEventNamesPerAppAndUnsupportedEvents(t *testing.T) {
	want := map[string][]string{ // palaia event → Claude, Codex, Gemini, Antigravity
		"session_start": {"SessionStart", "SessionStart", "SessionStart", "SessionStart"},
		"user_prompt":   {"UserPromptSubmit", "UserPromptSubmit", "BeforeAgent", ""},
		"pre_tool_use":  {"PreToolUse", "PreToolUse", "BeforeTool", "PreToolUse"},
		"post_tool_use": {"PostToolUse", "PostToolUse", "AfterTool", "PostToolUse"},
		"stop":          {"Stop", "Stop", "AfterAgent", "Stop"},
		"session_end":   {"SessionEnd", "SessionEnd", "SessionEnd", ""},
	}
	for ev, names := range want {
		for i, app := range AppIDs {
			if got := appEvent(ev, app); got != names[i] {
				t.Errorf("%s in %s = %q, want %q", ev, app, got, names[i])
			}
		}
	}
	e := &engine{l: newLocal(), program: prog}
	e.l.Apps[appAntigravity] = &AppChoice{Mode: modeFile}
	e.l.Approved["h-end"] = &HookVersion{ID: "h-end", Event: "session_end", Command: "x", TimeoutS: 1, Apps: []string{appAntigravity}}
	specs, unsupported := e.desiredHooks(appAntigravity)
	if len(specs) != 0 || len(unsupported) != 1 || unsupported[0] != "h-end" {
		t.Errorf("specs %+v unsupported %v", specs, unsupported)
	}
	r := e.report(nil)
	if len(r.Hooks) != 1 || r.Hooks[0].State != stNotSupported {
		t.Errorf("report %+v", r.Hooks)
	}
}

func TestNotJSONIsDamaged(t *testing.T) {
	for _, text := range []string{"{ // comment\n}", "[1,2]", "{\"a\": 1} trailing", "{\"hooks\": []}"} {
		ed := hookEditor{app: appClaude, programs: []string{prog}}
		_, _, err := ed.add(text, []hookSpec{specFor(appClaude, "x", "Stop", "", 1)})
		if _, ok := err.(*damagedError); !ok {
			t.Errorf("%q: err %v", text, err)
		}
	}
}

// A hash an earlier palaia remembered (events in the file's order) does not
// turn into a local change with the update to this one.
func TestRememberedFileOrderHashIsNoLocalChange(t *testing.T) {
	w := newWorld(t)
	e := &engine{l: newLocal(), p: places{home: w.home, claudeDir: w.claude}, program: prog}
	ed := hookEditor{app: appClaude, programs: []string{prog}}
	old := []hookSpec{specFor(appClaude, "briefing", "SessionStart", "", 10), specFor(appClaude, "h-1", "PostToolUse", "", 5)}
	text, _, err := ed.add("{}\n", old)
	if err != nil {
		t.Fatal(err)
	}
	path := e.p.hookFile(appClaude)
	write(t, path, text)
	hf := &HookFileState{App: appClaude, State: stInSync, LastWritten: ed.fileOrderSHA(text)}
	if now, _ := ed.ownedSHA(text); now == hf.LastWritten {
		t.Fatal("the two orders give one hash; this test shows nothing")
	}
	e.applyHooks(path, hf, append(old, specFor(appClaude, "h-2", "Stop", "", 5)), false)
	if hf.State != stInSync || !strings.Contains(read(t, path), "agents hook h-2") {
		t.Errorf("state %q (%s):\n%s", hf.State, hf.Detail, read(t, path))
	}
}
