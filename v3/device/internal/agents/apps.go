package agents

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
)

// The apps palaia sets up on a computer, and the fixed table of the files
// each one reads (SPEC-710, "Agent files"). The hub never sends a path:
// what goes where is decided here.

const (
	appClaude      = "claude-code-cli"
	appCodex       = "codex"
	appGemini      = "gemini-cli"
	appAntigravity = "antigravity"
)

// AppIDs are the apps with files and hooks on a computer, in display order.
var AppIDs = []string{appClaude, appCodex, appGemini, appAntigravity}

var appLabels = map[string]string{
	appClaude:      "Claude Code",
	appCodex:       "Codex",
	appGemini:      "Gemini CLI",
	appAntigravity: "Antigravity",
}

func appLabel(app string) string {
	if l, ok := appLabels[app]; ok {
		return l
	}
	return app
}

func knownApp(app string) bool { _, ok := appLabels[app]; return ok }

// places are the folders the table is built from, read from the
// environment once per command.
type places struct {
	home, claudeDir, codexDir, geminiDir string
}

func currentPlaces() (places, error) {
	home, err := os.UserHomeDir()
	if err != nil || home == "" {
		return places{}, errors.New("cannot find your home folder")
	}
	p := places{home: home, geminiDir: filepath.Join(home, ".gemini")}
	p.claudeDir = os.Getenv("CLAUDE_CONFIG_DIR")
	if p.claudeDir == "" {
		p.claudeDir = filepath.Join(home, ".claude")
	}
	p.codexDir = os.Getenv("CODEX_HOME")
	if p.codexDir == "" {
		p.codexDir = filepath.Join(home, ".codex")
	}
	return p, nil
}

func exists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

func onPath(names ...string) bool {
	for _, n := range names {
		if _, err := exec.LookPath(n); err == nil {
			return true
		}
	}
	return false
}

// detect reports whether app is present on this computer: its config
// folder exists or its program is on PATH.
func (p places) detect(app string) bool {
	switch app {
	case appClaude:
		return exists(p.claudeDir) || onPath("claude")
	case appCodex:
		return exists(p.codexDir) || onPath("codex")
	case appGemini:
		return exists(filepath.Join(p.geminiDir, "settings.json")) || onPath("gemini")
	case appAntigravity:
		if m, _ := filepath.Glob(filepath.Join(p.geminiDir, "antigravity*")); len(m) > 0 {
			for _, d := range m {
				if info, err := os.Stat(d); err == nil && info.IsDir() {
					return true
				}
			}
		}
		return onPath("agy", "antigravity")
	}
	return false
}

// hookFile is the config file an app reads its hooks from.
func (p places) hookFile(app string) string {
	switch app {
	case appClaude:
		return filepath.Join(p.claudeDir, "settings.json")
	case appCodex:
		return filepath.Join(p.codexDir, "hooks.json")
	case appGemini:
		return filepath.Join(p.geminiDir, "settings.json")
	case appAntigravity:
		return filepath.Join(p.geminiDir, "config", "hooks.json")
	}
	return ""
}

// User-level slots and their files.
const (
	slotClaude      = "claude"
	slotCodex       = "codex"
	slotGemini      = "gemini"
	slotAntigravity = "antigravity"
	// Project-level slots (registered repos only).
	slotClaudeLocal = "claude-local"
	slotAgents      = "agents"
	// slotGemini doubles as the project slot for GEMINI.md.
)

func (p places) userSlotPath(slot string) string {
	switch slot {
	case slotClaude:
		return filepath.Join(p.claudeDir, "CLAUDE.md")
	case slotCodex:
		return filepath.Join(p.codexDir, "AGENTS.md")
	case slotGemini:
		return filepath.Join(p.geminiDir, "GEMINI.md")
	case slotAntigravity:
		return filepath.Join(p.geminiDir, "AGENTS.md")
	}
	return ""
}

func projectSlotFile(slot string) string {
	switch slot {
	case slotClaudeLocal:
		return "CLAUDE.local.md"
	case slotAgents:
		return "AGENTS.md"
	case slotGemini:
		return "GEMINI.md"
	}
	return ""
}

// AppChoice is how one app gets palaia's rules and agent text here.
type AppChoice struct {
	Mode  string `json:"mode"` // "hook" or "file"
	Files bool   `json:"files"`
}

// servesFiles: the app reads palaia's block when it wants the agent text
// there, or the rules (no hook).
func (c *AppChoice) servesFiles() bool { return c.Files || c.Mode == modeFile }

const (
	modeHook = "hook"
	modeFile = "file"
)

// userSlotOf is the user-level slot app reads palaia's block from, given
// the apps set up: Antigravity shares Gemini CLI's GEMINI.md when both are
// set up, so the file carries one block for both.
func userSlotOf(app string, apps map[string]*AppChoice) string {
	switch app {
	case appClaude:
		return slotClaude
	case appCodex:
		return slotCodex
	case appGemini:
		return slotGemini
	case appAntigravity:
		if apps[appGemini] != nil {
			return slotGemini
		}
		return slotAntigravity
	}
	return ""
}

// projectSlotOf is the repo file app reads palaia's block from. Antigravity
// reads both AGENTS.md and GEMINI.md in a workspace, so it shares the one
// another app set up here reads anyway.
func projectSlotOf(app string, apps map[string]*AppChoice) string {
	switch app {
	case appClaude:
		return slotClaudeLocal
	case appCodex:
		return slotAgents
	case appGemini:
		return slotGemini
	case appAntigravity:
		if apps[appCodex] == nil && apps[appGemini] != nil {
			return slotGemini
		}
		return slotAgents
	}
	return ""
}

// slotUse is one slot with the apps that read palaia's block in it, and
// which parts of the block they asked for.
type slotUse struct {
	slot         string
	apps         []string
	includeRules bool
	includeText  bool
}

// slotsFor lists the slots the set-up apps use at one level, sorted.
func slotsFor(apps map[string]*AppChoice, project bool) []slotUse {
	by := map[string]*slotUse{}
	for _, app := range AppIDs {
		c := apps[app]
		if c == nil || !c.servesFiles() {
			continue
		}
		slot := userSlotOf(app, apps)
		if project {
			slot = projectSlotOf(app, apps)
		}
		u := by[slot]
		if u == nil {
			u = &slotUse{slot: slot}
			by[slot] = u
		}
		u.apps = append(u.apps, app)
		if c.Mode == modeFile {
			u.includeRules = true
		}
		if c.Files {
			u.includeText = true
		}
	}
	out := make([]slotUse, 0, len(by))
	for _, u := range by {
		sort.Strings(u.apps)
		out = append(out, *u)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].slot < out[j].slot })
	return out
}

// The palaia event names and what each app calls them; "" = the app has no
// such event (SPEC-710, "Hooks").
var eventNames = map[string]map[string]string{
	"session_start": {appClaude: "SessionStart", appCodex: "SessionStart", appGemini: "SessionStart", appAntigravity: "SessionStart"},
	"user_prompt":   {appClaude: "UserPromptSubmit", appCodex: "UserPromptSubmit", appGemini: "BeforeAgent"},
	"pre_tool_use":  {appClaude: "PreToolUse", appCodex: "PreToolUse", appGemini: "BeforeTool", appAntigravity: "PreToolUse"},
	"post_tool_use": {appClaude: "PostToolUse", appCodex: "PostToolUse", appGemini: "AfterTool", appAntigravity: "PostToolUse"},
	"stop":          {appClaude: "Stop", appCodex: "Stop", appGemini: "AfterAgent", appAntigravity: "Stop"},
	"session_end":   {appClaude: "SessionEnd", appCodex: "SessionEnd", appGemini: "SessionEnd"},
}

func appEvent(event, app string) string { return eventNames[event][app] }

// sessionMatcher is the matcher of the briefing hook: every way a session
// starts (Gemini CLI has no "compact" start).
func sessionMatcher(app string) string {
	switch app {
	case appClaude, appCodex:
		return "startup|resume|clear|compact"
	case appGemini:
		return "startup|resume|clear"
	}
	return ""
}

// briefingTimeout is the briefing hook's timeout in seconds: its own budget
// is 5 s, the rest is room for starting the program.
const briefingTimeout = 10

func fmtApps(apps []string) string {
	s := ""
	for i, a := range apps {
		if i > 0 {
			s += ", "
		}
		s += appLabel(a)
	}
	return s
}
