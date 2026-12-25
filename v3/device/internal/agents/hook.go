package agents

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os/exec"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/hub"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// briefingBudget bounds everything the session-start hook does with the
// hub, so a slow hub never delays a session by more.
const briefingBudget = 5 * time.Second

// syncEvery: the session-start hook syncs when the last sync is older.
const syncEvery = 10 * time.Minute

// hook is `palaia agents hook …`, run by the AI apps.
func (x *cmd) hook(ctx context.Context, args []string) int {
	if len(args) == 0 {
		fmt.Fprintln(x.env.Stderr, "palaia: usage: palaia agents hook briefing --app A | HOOK-ID --app A --sha S")
		return 0
	}
	if args[0] == "briefing" {
		fs := newFlagSet("hook")
		app := fs.String("app", "", "")
		if _, err := parse(fs, args[1:]); err != nil || !knownApp(*app) {
			return 0 // a broken hook entry must not break a session
		}
		x.briefing(ctx, *app)
		return 0
	}
	return x.runHook(args)
}

// hookInput is what the apps send a hook on stdin, as far as palaia reads
// it.
type hookInput struct {
	Cwd            string   `json:"cwd"`
	WorkspacePaths []string `json:"workspacePaths"`
}

// briefing prints the session-start briefing in the app's format. It never
// fails a session: every problem ends in no output.
func (x *cmd) briefing(ctx context.Context, app string) {
	raw, _ := io.ReadAll(io.LimitReader(x.env.Stdin, 1<<20))
	l, err := loadLocal()
	if err != nil || l == nil || l.Stopped || l.Apps[app] == nil || x.checkSignIn(l) != nil {
		return
	}
	var in hookInput
	_ = json.Unmarshal(raw, &in)
	cwd := in.Cwd
	if cwd == "" && app == appAntigravity && len(in.WorkspacePaths) > 0 {
		cwd = in.WorkspacePaths[0]
	}
	root := ""
	if cwd != "" {
		root = findRepoRoot(cwd)
	}
	remotes := []string{}
	if root != "" {
		remotes = repoRemotes(root)
	}
	ctx, cancel := context.WithTimeout(ctx, briefingBudget)
	defer cancel()
	sess, err := x.connect()
	if errors.Is(err, ErrNotSignedIn) {
		return
	}
	var hubc Hub
	if err == nil {
		// The client and the sign-in it is checked against come from one
		// read: the folder and remotes never go to a hub signed in to since
		// the check above.
		if hubc, err = sess.For(l); err != nil {
			return
		}
	}
	text, reached := "", false
	if err == nil {
		b, berr := hubc.AgentsBriefing(ctx, &hub.AgentsBriefingRequest{App: app, Cwd: cwd, Remotes: remotes})
		if berr == nil {
			reached = true
			text = b.Text
			project := ""
			if b.Project != nil {
				project = b.Project.ID
			}
			x.cacheBriefing(sess, app, project, cwd, remotes, text)
		}
	}
	if !reached {
		project := ""
		if cwd != "" {
			project = l.folderProject(cwd, remotes)
		}
		c := l.Briefings[briefingKey(app, project)]
		if c == nil && project != "" {
			c = l.Briefings[briefingKey(app, "")]
		}
		if c != nil && c.Text != "" {
			text = fmt.Sprintf("(palaia was not reachable; this is the copy from %s)\n%s", c.At.Local().Format("2006-01-02 15:04"), c.Text)
		}
	}
	if reached && ctx.Err() == nil && (l.LastSync == nil || x.env.Now().Sub(*l.LastSync) > syncEvery) {
		x.syncFromHook(ctx, sess)
	}
	if text == "" {
		return
	}
	var out any
	if app == appAntigravity {
		out = map[string]any{"injectSteps": []any{map[string]any{"systemMessage": map[string]any{"systemMessage": text}}}}
	} else {
		out = map[string]any{"hookSpecificOutput": map[string]any{"hookEventName": "SessionStart", "additionalContext": text}}
	}
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(out)
	_, _ = x.env.Stdout.Write(b.Bytes())
}

// cacheBriefing keeps the briefing sess's hub sent for offline starts. It
// never waits for the agents lock: when a sync holds it, the copy is simply
// not updated. While the hub was asked, the setup may have been stopped,
// removed, or made again for another sign-in: the answer is kept only in a
// running setup for that same sign-in that still serves app.
func (x *cmd) cacheBriefing(sess *Session, app, project, cwd string, remotes []string, text string) {
	unlock, ok, err := state.TryLock(state.AgentsLock)
	if err != nil || !ok {
		return
	}
	defer unlock()
	l, err := loadLocal()
	if err != nil || l == nil || l.Stopped || l.Apps[app] == nil || x.checkSignIn(l) != nil {
		return
	}
	if _, err := sess.For(l); err != nil {
		return
	}
	key := briefingKey(app, project)
	if text == "" {
		delete(l.Briefings, key)
	} else {
		l.Briefings[key] = &CachedBriefing{Text: text, At: x.env.Now().UTC()}
	}
	if cwd != "" {
		l.rememberFolder(cwd, project, remotes, x.env.Now())
	}
	_ = l.save()
}

// syncFromHook runs a sync within what is left of the hook's budget, when
// no other sync runs.
func (x *cmd) syncFromHook(ctx context.Context, sess *Session) {
	if x.checkProgram() != nil {
		return
	}
	unlock, ok, err := state.TryLock(state.AgentsLock)
	if err != nil || !ok {
		return
	}
	defer unlock()
	l, err := loadLocal()
	if err != nil || l == nil || l.Stopped || x.checkSignIn(l) != nil {
		return
	}
	p, err := currentPlaces()
	if err != nil {
		return
	}
	_ = x.doSync(ctx, l, p, sess, true)
}

// runHook runs the command approved on this computer for the hook entry
// that invoked it (`HOOK-ID --app A --sha S`), with the app's stdin, stdout
// and stderr, and returns its exit code. The hub is never asked: what runs
// is what was approved here. It runs only when the entry was written for
// exactly the version approved now for that app (S is that version's
// entrySHA for A, which covers the event, matcher, command and timeout) and
// the app is set up here. Anything else, an unknown or unapproved id, an
// entry from another version, app or earlier palaia, runs nothing and lets
// the app go on (exit 0).
func (x *cmd) runHook(args []string) int {
	id := args[0]
	fs := newFlagSet("hook")
	app := fs.String("app", "", "")
	sha := fs.String("sha", "", "")
	rest, perr := parse(fs, args[1:])
	l, err := loadLocal()
	if err != nil || l == nil {
		fmt.Fprintf(x.env.Stderr, "palaia: hook %q is not set up on this computer; nothing was run\n", id)
		return 0
	}
	if l.Stopped {
		fmt.Fprintf(x.env.Stderr, "palaia: palaia is stopped on this computer; hook %q was not run\n", id)
		return 0
	}
	if err := x.checkSignIn(l); err != nil {
		fmt.Fprintf(x.env.Stderr, "palaia: hook %q was not run: %v.\n", id, err)
		return 0
	}
	h := l.Approved[id]
	if h == nil || h.ID != id {
		fmt.Fprintf(x.env.Stderr, "palaia: hook %q is not approved on this computer; run `palaia agents approve` to review it. Nothing was run.\n", id)
		return 0
	}
	if why := entryMismatch(l, h, *app, *sha, perr != nil || len(rest) > 0); why != "" {
		fmt.Fprintf(x.env.Stderr, "palaia: hook %q was not run: %s. `palaia agents sync` writes palaia's entries as approved here; `palaia agents status` shows them.\n", id, why)
		return 0
	}
	c := shellCommand(h.Command)
	c.Stdin, c.Stdout, c.Stderr = x.env.Stdin, x.env.Stdout, x.env.Stderr
	if err := c.Run(); err != nil {
		var exit *exec.ExitError
		if errors.As(err, &exit) {
			if code := exit.ExitCode(); code >= 0 {
				return code
			}
			return 1
		}
		fmt.Fprintf(x.env.Stderr, "palaia: hook %q could not run: %v\n", id, err)
		return 1
	}
	return 0
}

// entryMismatch is why the entry that invoked approved hook h (its app and
// sha, malformed: its arguments did not parse) may not run h's command; ""
// when it may.
func entryMismatch(l *Local, h *HookVersion, app, sha string, malformed bool) string {
	switch {
	case malformed:
		return "its hook entry has arguments palaia does not know"
	case app == "" || sha == "":
		return "its hook entry names no app and no approved version (an earlier palaia wrote it)"
	case !knownApp(app) || l.Apps[app] == nil:
		return fmt.Sprintf("its hook entry is for %s, which palaia does not serve on this computer", app)
	case !contains(h.Apps, app) || appEvent(h.Event, app) == "":
		return fmt.Sprintf("the version approved here (%d) is not for %s", h.Version, appLabel(app))
	case sha != h.entrySHA(app):
		return fmt.Sprintf("its hook entry was written for another version, event or matcher than version %d approved here for %s", h.Version, appLabel(app))
	}
	return ""
}
