// Package agents is `palaia agents …` on a computer (SPEC-710): it keeps
// palaia's block in the AI apps' instruction files and palaia's entries in
// their hook configs in sync with the hub, delivers the session-start
// briefing, and runs the hook commands approved on this computer.
package agents

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/hub"
)

// Hub is what the agents commands need from the hub.
type Hub interface {
	AgentsBriefing(ctx context.Context, req *hub.AgentsBriefingRequest) (*hub.AgentsBriefing, error)
	AgentsSync(ctx context.Context, req *hub.AgentsSyncRequest) (*hub.AgentsSync, error)
	AgentsReport(ctx context.Context, r *hub.AgentsReport) error
}

// ErrNotSignedIn is what Env.Connect returns when this device has no
// sign-in; the session-start hook then stays silent.
var ErrNotSignedIn = errors.New("this device is not signed in yet; run `palaia signin --hub https://your-palaia-address`")

// Session is one read of this device's sign-in: a hub client with the
// device's key, and the hub address and device id of that same sign-in.
// Nothing is sent with it before For has checked it against agents.json.
type Session struct {
	Hub    Hub
	HubURL string
	Device string
}

// For is the session's hub client when agents.json belongs to its sign-in,
// else why not; with an error nothing may be sent (another session signed
// in elsewhere since agents.json was set up or since this command began).
func (s *Session) For(l *Local) (Hub, error) {
	if err := l.otherSignIn(s.HubURL, s.Device); err != nil {
		return nil, err
	}
	return s.Hub, nil
}

// Env is what the commands get from the program around them.
type Env struct {
	Stdin  io.Reader
	Stdout io.Writer
	Stderr io.Writer
	// Interactive is true when a person can answer questions on Stdin.
	Interactive bool
	// Connect reads this device's sign-in once and returns a hub client
	// with its key together with the hub address and device id of that
	// same read, or ErrNotSignedIn.
	Connect func() (*Session, error)
	// Identity returns the hub address and device id of this device's
	// sign-in, or ErrNotSignedIn; it reads no key and asks no hub.
	Identity func() (hubURL, device string, err error)
	// Program is the absolute path of this program, named in hook commands.
	Program string
	Now     func() time.Time
}

// Usage is the `palaia agents` help.
const Usage = `palaia agents — keep your AI apps' rules, instruction files and hooks in sync

Usage:
  palaia agents setup [--app A …] [--hook|--no-hook] [--files|--no-files] [--yes]
                               choose which apps palaia serves here and how
  palaia agents sync [--dry-run] [--quiet]
                               fetch rules, texts and hooks and write them
  palaia agents status         show apps, files and hooks on this computer
  palaia agents diff           show how palaia's blocks differ from the files
  palaia agents resolve FILE --take-palaia|--keep-mine
                               decide about a file you changed by hand
  palaia agents approve [HOOK-ID …] [--yes]
                               approve hook commands to run on this computer
  palaia agents repo add [FOLDER] [--yes]
                               let palaia write its block into a repo's files
  palaia agents repo remove [FOLDER]
                               take palaia's blocks out of a repo again
  palaia agents remove [--app A …]
                               take out everything palaia put here
  palaia agents hook briefing --app A | HOOK-ID --app A --sha S
                               run by the AI apps, not by you

Apps: claude-code-cli, codex, gemini-cli, antigravity. palaia writes only its
own marked block and its own hook entries, and only where you said yes.
No background service is installed: the session-start hook syncs, and you
can run "palaia agents sync" yourself or from your own scheduler.
`

type cmd struct {
	env *Env
	in  *bufio.Reader
}

// Main runs `palaia agents ARGS` and returns the exit code.
func Main(ctx context.Context, args []string, env *Env) int {
	if env.Now == nil {
		env.Now = time.Now
	}
	if env.Stdin == nil {
		env.Stdin = strings.NewReader("")
	}
	x := &cmd{env: env, in: bufio.NewReader(env.Stdin)}
	if len(args) == 0 {
		fmt.Fprint(env.Stderr, Usage)
		return 2
	}
	var err error
	switch args[0] {
	case "setup":
		err = x.setup(ctx, args[1:])
	case "sync":
		err = x.syncCmd(ctx, args[1:])
	case "status":
		err = x.status(args[1:])
	case "diff":
		err = x.diff(ctx, args[1:])
	case "resolve":
		err = x.resolve(ctx, args[1:])
	case "approve":
		err = x.approve(ctx, args[1:])
	case "repo":
		err = x.repo(ctx, args[1:])
	case "remove":
		err = x.remove(ctx, args[1:])
	case "hook":
		return x.hook(ctx, args[1:])
	case "help", "--help", "-h":
		fmt.Fprint(env.Stdout, Usage)
		return 0
	default:
		fmt.Fprintf(env.Stderr, "palaia: unknown command \"agents %s\"\n\n%s", args[0], Usage)
		return 2
	}
	if err != nil {
		fmt.Fprintf(env.Stderr, "palaia: %v\n", err)
		return 1
	}
	return 0
}

// appList is a repeatable --app flag.
type appList []string

func (a *appList) String() string { return strings.Join(*a, ",") }
func (a *appList) Set(v string) error {
	for _, s := range strings.Split(v, ",") {
		s = strings.TrimSpace(s)
		if !knownApp(s) {
			return fmt.Errorf("unknown app %q (palaia sets up %s)", s, strings.Join(AppIDs, ", "))
		}
		if !contains(*a, s) {
			*a = append(*a, s)
		}
	}
	return nil
}

func newFlagSet(name string) *flag.FlagSet { return flag.NewFlagSet(name, flag.ContinueOnError) }

// parse parses flags anywhere among the arguments and returns the others.
func parse(fs *flag.FlagSet, args []string) ([]string, error) {
	fs.SetOutput(io.Discard)
	var rest []string
	for {
		if err := fs.Parse(args); err != nil {
			return nil, err
		}
		if fs.NArg() == 0 {
			return rest, nil
		}
		rest = append(rest, fs.Arg(0))
		args = fs.Args()[1:]
	}
}

// ask asks one question; an empty answer is def.
func (x *cmd) ask(question, def string) (string, error) {
	fmt.Fprint(x.env.Stdout, question+" ")
	line, err := x.in.ReadString('\n')
	if err != nil && line == "" {
		fmt.Fprintln(x.env.Stdout)
		return "", errors.New("no answer was given; nothing was changed")
	}
	line = strings.TrimSpace(line)
	if line == "" {
		return def, nil
	}
	return strings.ToLower(line), nil
}

func (x *cmd) yesNo(question string, def bool) (bool, error) {
	hint := "[y/N]"
	if def {
		hint = "[Y/n]"
	}
	for {
		a, err := x.ask(question+" "+hint, map[bool]string{true: "y", false: "n"}[def])
		if err != nil {
			return false, err
		}
		switch a {
		case "y", "yes", "j", "ja":
			return true, nil
		case "n", "no", "nein":
			return false, nil
		}
		fmt.Fprintln(x.env.Stdout, "Please answer y or n.")
	}
}

func (x *cmd) out(format string, args ...any) { fmt.Fprintf(x.env.Stdout, format+"\n", args...) }

func (x *cmd) connect() (*Session, error) {
	if x.env.Connect == nil {
		return nil, ErrNotSignedIn
	}
	return x.env.Connect()
}

// signIn is this device's sign-in: hub address and device id.
func (x *cmd) signIn() (hubURL, device string, err error) {
	if x.env.Identity == nil {
		return "", "", ErrNotSignedIn
	}
	return x.env.Identity()
}

// checkSignIn returns nil when agents.json belongs to this device's
// sign-in, else why not and how to start again.
func (x *cmd) checkSignIn(l *Local) error {
	hubURL, device, err := x.signIn()
	if err != nil {
		return err
	}
	return l.otherSignIn(hubURL, device)
}

// loadFor is loadSetUp for the sign-in of session s.
func loadFor(s *Session) (*Local, error) {
	l, err := loadSetUp()
	if err != nil {
		return nil, err
	}
	if _, err := s.For(l); err != nil {
		return nil, err
	}
	return l, nil
}

// loadOwn is loadSetUp for this device's sign-in.
func (x *cmd) loadOwn() (*Local, error) {
	l, err := loadSetUp()
	if err != nil {
		return nil, err
	}
	if err := x.checkSignIn(l); err != nil {
		return nil, err
	}
	return l, nil
}

func (x *cmd) engine(l *Local, p places, dryRun bool) *engine {
	return &engine{l: l, p: p, program: x.env.Program, dryRun: dryRun, out: x.env.Stdout, now: x.env.Now}
}

// adoptProgram records the program path the hook commands name now; the
// old one stays known, so its entries are still found and replaced.
func (x *cmd) adoptProgram(l *Local) {
	if l.Program != "" && l.Program != x.env.Program && !contains(l.OldPrograms, l.Program) {
		l.OldPrograms = append(l.OldPrograms, l.Program)
	}
	l.Program = x.env.Program
}

func (x *cmd) checkProgram() error {
	if x.env.Program == "" || !filepath.IsAbs(x.env.Program) || strings.ContainsAny(x.env.Program, "\"\n\r") {
		return fmt.Errorf("cannot tell where this palaia program is (%q); run it by its full path", x.env.Program)
	}
	return nil
}

func loadSetUp() (*Local, error) {
	l, err := loadLocal()
	if err != nil {
		return nil, err
	}
	if l == nil {
		return nil, errors.New("palaia agents is not set up on this computer; run `palaia agents setup`")
	}
	return l, nil
}

// --- setup ---

func (x *cmd) setup(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("setup", flag.ContinueOnError)
	var apps appList
	fs.Var(&apps, "app", "")
	hookF := fs.Bool("hook", false, "")
	noHook := fs.Bool("no-hook", false, "")
	filesF := fs.Bool("files", false, "")
	noFiles := fs.Bool("no-files", false, "")
	yes := fs.Bool("yes", false, "")
	rest, err := parse(fs, args)
	if err != nil {
		return err
	}
	if len(rest) > 0 {
		return fmt.Errorf("unexpected argument %q", rest[0])
	}
	if *hookF && *noHook || *filesF && *noFiles {
		return errors.New("choose either --hook or --no-hook, and either --files or --no-files")
	}
	if !x.env.Interactive || *yes {
		if !*yes || !(*hookF || *noHook) || !(*filesF || *noFiles) {
			return errors.New("setup asks questions; without a terminal give --yes with --hook or --no-hook and --files or --no-files (and --app to choose apps)")
		}
	}
	if err := x.checkProgram(); err != nil {
		return err
	}
	sess, err := x.connect()
	if err != nil {
		return err
	}
	p, err := currentPlaces()
	if err != nil {
		return err
	}
	unlock, err := lockLocal()
	if err != nil {
		return err
	}
	defer unlock()
	l, err := loadLocal()
	if err != nil {
		return err
	}
	if l == nil {
		// Set up for the sign-in the hub client belongs to: both come from
		// one read.
		l = newLocal()
		l.Hub, l.Device = sess.HubURL, sess.Device
	} else if _, err := sess.For(l); err != nil {
		return err
	}
	candidates := []string(apps)
	if len(candidates) == 0 {
		for _, app := range AppIDs {
			if p.detect(app) {
				candidates = append(candidates, app)
			}
		}
		if len(candidates) == 0 {
			return errors.New("palaia found none of Claude Code, Codex, Gemini CLI and Antigravity on this computer (no config folder, no program on PATH); install one, or name it with --app")
		}
	}
	interactive := x.env.Interactive && !*yes
	chosen := map[string]*AppChoice{}
	for _, app := range candidates {
		if !p.detect(app) {
			x.out("%s was not found on this computer; palaia sets it up as you asked.", appLabel(app))
		}
		c := &AppChoice{Mode: modeHook, Files: true}
		if old := l.Apps[app]; old != nil {
			*c = *old
		}
		if !interactive {
			c.Mode = map[bool]string{true: modeHook, false: modeFile}[*hookF]
			c.Files = *filesF
			chosen[app] = c
			continue
		}
		ok, err := x.yesNo(fmt.Sprintf("\nSet up %s on this computer?", appLabel(app)), true)
		if err != nil {
			return err
		}
		if !ok {
			continue
		}
		for {
			def := "h"
			if c.Mode == modeFile {
				def = "f"
			}
			a, err := x.ask(fmt.Sprintf("  Give %s palaia's rules by a hook at each session start (h, recommended) or inside its instruction file (f)? [%s]", appLabel(app), map[string]string{"h": "H/f", "f": "h/F"}[def]), def)
			if err != nil {
				return err
			}
			if a == "h" || a == "hook" {
				c.Mode = modeHook
				break
			}
			if a == "f" || a == "file" {
				c.Mode = modeFile
				break
			}
			x.out("  Please answer h or f.")
		}
		if c.Files, err = x.yesNo(fmt.Sprintf("  Put palaia's agent text into %s's instruction file?", appLabel(app)), c.Files); err != nil {
			return err
		}
		chosen[app] = c
	}
	if len(chosen) == 0 {
		x.out("Nothing was set up.")
		return nil
	}
	for app, c := range chosen {
		l.Apps[app] = c
	}
	x.adoptProgram(l)
	if err := x.askConsent(l, p, "", interactive, *yes); err != nil {
		return err
	}
	if err := l.save(); err != nil {
		return err
	}
	x.warnings(p, l)
	syncErr := x.doSync(ctx, l, p, sess, false)
	hooksErr := x.hookWriteErrors(l, p)
	if hf := l.HookFiles[p.hookFile(appCodex)]; l.Apps[appCodex] != nil && l.Apps[appCodex].Mode == modeHook && (syncErr != nil || hf != nil && hf.State == stInSync) {
		x.out("Codex runs palaia's session-start hook only after you trust it: open /hooks in Codex and trust it. Its entry stays the same when your rules or hooks change, so this is needed once on this computer. The entries of your own hooks change with what you approve; Codex asks you to trust those again each time.")
	}
	if syncErr != nil {
		return fmt.Errorf("your choices are saved, but the first sync failed: %v; run `palaia agents sync` once the hub can be reached", syncErr)
	}
	x.out("")
	x.printSummary(l, p)
	return hooksErr
}

// hookWriteErrors names the hook configs of the apps set up here that
// palaia could not read or write at the last sync, so its hooks do not run
// there; nil when there are none.
func (x *cmd) hookWriteErrors(l *Local, p places) error {
	e := x.engine(l, p, true)
	var failed []string
	for _, path := range sortedKeys(l.HookFiles) {
		if hf := l.HookFiles[path]; hf.State == stError && !hf.Paused {
			failed = append(failed, fmt.Sprintf("%s (%s)", e.display(path), hf.Detail))
		}
	}
	if len(failed) == 0 {
		return nil
	}
	return fmt.Errorf("palaia's hooks could not be written into %s; run `palaia agents sync` once that is fixed", strings.Join(failed, ", "))
}

// askConsent asks, for every existing file palaia would add its block to
// and did not create, whether it may (only in repo when one is given).
func (x *cmd) askConsent(l *Local, p places, repo string, interactive, yes bool) error {
	e := x.engine(l, p, true)
	for _, pf := range e.plan() {
		if repo != "" && (pf.repo == nil || pf.repo.Path != repo) {
			continue
		}
		f := l.Files[pf.path]
		if f != nil && (f.CreatedByPalaia || f.Consent == "yes") {
			continue
		}
		raw, err := os.ReadFile(resolveLink(pf.path))
		if err != nil {
			continue // missing: palaia may create it for an app set up here
		}
		if s := scanBlock(string(raw)); s.found || s.damaged {
			continue
		}
		if f == nil {
			f = &FileState{Slot: pf.slot, Level: pf.level}
			if pf.repo != nil {
				f.Repo = pf.repo.Key
			}
			l.Files[pf.path] = f
		}
		switch {
		case yes:
			f.Consent = "yes"
		case interactive:
			ok, err := x.yesNo(fmt.Sprintf("May palaia add its block to %s (read by %s)? It never changes the rest of the file.", e.display(pf.path), fmtApps(pf.apps)), false)
			if err != nil {
				return err
			}
			f.Consent = map[bool]string{true: "yes", false: "no"}[ok]
		default:
			return fmt.Errorf("%s exists; give --yes to let palaia add its block to existing files", e.display(pf.path))
		}
	}
	return nil
}

func (x *cmd) warnings(p places, l *Local) {
	if l.Apps[appCodex] == nil {
		return
	}
	override := filepath.Join(p.codexDir, "AGENTS.override.md")
	if raw, err := os.ReadFile(override); err == nil && strings.TrimSpace(string(raw)) != "" {
		x.out("Note: %s is not empty, and Codex reads it instead of AGENTS.md, so palaia's block in AGENTS.md does not reach Codex while it is there.", homeRel(p.home, override))
	}
}

// --- sync ---

func (x *cmd) syncCmd(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("sync", flag.ContinueOnError)
	dry := fs.Bool("dry-run", false, "")
	quiet := fs.Bool("quiet", false, "")
	rest, err := parse(fs, args)
	if err != nil {
		return err
	}
	if len(rest) > 0 {
		return fmt.Errorf("unexpected argument %q", rest[0])
	}
	if err := x.checkProgram(); err != nil {
		return err
	}
	sess, err := x.connect()
	if err != nil {
		return err
	}
	p, err := currentPlaces()
	if err != nil {
		return err
	}
	unlock, err := lockLocal()
	if err != nil {
		return err
	}
	defer unlock()
	l, err := loadFor(sess)
	if err != nil {
		return err
	}
	if *dry {
		return x.dryRun(ctx, l, p, sess)
	}
	if err := x.doSync(ctx, l, p, sess, *quiet); err != nil {
		return err
	}
	if !*quiet {
		x.printSummary(l, p)
	}
	return x.hookWriteErrors(l, p)
}

func (x *cmd) dryRun(ctx context.Context, l *Local, p places, sess *Session) error {
	hubc, err := sess.For(l)
	if err != nil {
		return err
	}
	trial := l.clone()
	x.adoptProgram(trial)
	e := x.engine(trial, p, true)
	e.refreshRemotes()
	plan := e.plan()
	resp, err := hubc.AgentsSync(ctx, e.request(plan))
	if err != nil {
		return err
	}
	var notes strings.Builder
	e.out = &notes
	e.apply(plan, resp)
	if notes.Len() == 0 {
		x.out("Nothing would change.")
	} else {
		fmt.Fprint(x.env.Stdout, notes.String())
	}
	for _, id := range sortedKeys(trial.Pending) {
		if l.Pending[id] == nil {
			x.out("hook %q would wait for your approval", id)
		}
	}
	return nil
}

func (l *Local) clone() *Local {
	raw, _ := json.Marshal(l)
	var c Local
	_ = json.Unmarshal(raw, &c)
	c.init()
	return &c
}

// doSync runs one sync and reports; the caller holds the agents lock.
func (x *cmd) doSync(ctx context.Context, l *Local, p places, sess *Session, quiet bool) error {
	return x.syncWith(ctx, l, p, sess, nil, quiet)
}

// syncWith sends the sync request only when agents.json belongs to the
// sign-in sess was read from: repo paths and remotes never go to another
// hub or another sign-in, even when one began while this command ran.
func (x *cmd) syncWith(ctx context.Context, l *Local, p places, sess *Session, take map[string]bool, quiet bool) error {
	hubc, err := sess.For(l)
	if err != nil {
		return err
	}
	x.adoptProgram(l)
	e := x.engine(l, p, false)
	e.take = take
	e.refreshRemotes()
	plan := e.plan()
	resp, err := hubc.AgentsSync(ctx, e.request(plan))
	if err != nil {
		return err
	}
	e.apply(plan, resp)
	rev := resp.Revision
	l.Revision = &rev
	l.LastSync = timePtr(x.env.Now().UTC())
	if err := l.save(); err != nil {
		return err
	}
	if err := hubc.AgentsReport(ctx, e.report(plan)); err != nil && !quiet {
		fmt.Fprintf(x.env.Stderr, "palaia: the hub could not be told this computer's state (%v); it is told at the next sync\n", err)
	}
	return nil
}

// --- status ---

var stateWords = map[string]string{
	stInSync:   "in sync",
	stChanged:  "changed here",
	stRemoved:  "palaia's block removed here",
	stPaused:   "paused (you keep your version)",
	stDamaged:  "damaged, left alone",
	stDeclined: "palaia may not write here",
	stError:    "error",
}

func (x *cmd) status(args []string) error {
	if len(args) > 0 {
		return fmt.Errorf("unexpected argument %q", args[0])
	}
	p, err := currentPlaces()
	if err != nil {
		return err
	}
	l, err := loadSetUp()
	if err != nil {
		return err
	}
	x.printSummary(l, p)
	x.warnings(p, l)
	if err := x.checkSignIn(l); err != nil {
		x.out("\nNote: %v.", err)
	}
	return nil
}

func (x *cmd) printSummary(l *Local, p places) {
	e := x.engine(l, p, false)
	if l.LastSync != nil {
		rev := ""
		if l.Revision != nil {
			rev = fmt.Sprintf(", revision %d", *l.Revision)
		}
		x.out("Last sync: %s%s", l.LastSync.Local().Format("2006-01-02 15:04"), rev)
	} else {
		x.out("Last sync: never")
	}
	if l.Stopped {
		x.out("palaia was stopped on this computer from the dashboard: its blocks and hooks are taken out. After \"Resume\" there, run `palaia agents sync`.")
	}
	x.out("\nApps:")
	for _, app := range AppIDs {
		c := l.Apps[app]
		if c == nil {
			continue
		}
		how := "rules by hook at session start"
		if c.Mode == modeFile {
			how = "rules in the instruction file"
		}
		text := "agent text in the file"
		if !c.Files {
			text = "no agent text"
		}
		x.out("  %-12s %s, %s", appLabel(app), how, text)
	}
	paths := sortedKeys(l.Files)
	if len(paths) > 0 {
		x.out("\nFiles:")
	}
	for _, path := range paths {
		f := l.Files[path]
		if f.State == "" {
			continue // palaia has not written there yet
		}
		line := fmt.Sprintf("  %-40s %s", e.display(path), orWord(stateWords[f.State], f.State))
		x.out("%s", line)
		if f.Detail != "" && f.State != stInSync {
			x.out("      %s", f.Detail)
		}
	}
	for _, path := range sortedKeys(l.HookFiles) {
		hf := l.HookFiles[path]
		if hf.State != stInSync && hf.State != "" {
			x.out("  %-40s %s", e.display(path), orWord(stateWords[hf.State], hf.State))
			if hf.Detail != "" {
				x.out("      %s", hf.Detail)
			}
		}
	}
	ids := e.hookIDs()
	if len(ids) > 0 {
		x.out("\nHooks:")
	}
	for _, id := range ids {
		a, pd := l.Approved[id], l.Pending[id]
		h := a
		if h == nil {
			h = pd
		}
		line := fmt.Sprintf("  %-12s %s (%s) in %s", id, orWord(h.Name, id), h.Event, fmtApps(h.Apps))
		switch {
		case a != nil && pd != nil:
			line += fmt.Sprintf(": version %d runs, version %d waits for your approval", a.Version, pd.Version)
		case a != nil:
			line += fmt.Sprintf(": version %d approved", a.Version)
		default:
			line += fmt.Sprintf(": version %d waits for your approval", pd.Version)
		}
		x.out("%s", line)
	}
	if len(l.Pending) > 0 {
		x.out("Run `palaia agents approve` to review the hooks that wait.")
	}
	if len(l.Repos) > 0 {
		x.out("\nRepos:")
	}
	for _, r := range l.Repos {
		x.out("  %-40s %s", homeRel(p.home, r.Path), strings.Join(r.Remotes, ", "))
	}
}

func orWord(s, def string) string {
	if s == "" {
		return def
	}
	return s
}

func sortedKeys[V any](m map[string]V) []string {
	out := make([]string, 0, len(m))
	for k := range m {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}

// --- diff ---

func (x *cmd) diff(ctx context.Context, args []string) error {
	if len(args) > 0 {
		return fmt.Errorf("unexpected argument %q", args[0])
	}
	sess, err := x.connect()
	if err != nil {
		return err
	}
	p, err := currentPlaces()
	if err != nil {
		return err
	}
	l, err := loadFor(sess)
	if err != nil {
		return err
	}
	hubc, err := sess.For(l)
	if err != nil {
		return err
	}
	e := x.engine(l.clone(), p, true)
	e.refreshRemotes()
	plan := e.plan()
	resp, err := hubc.AgentsSync(ctx, e.request(plan))
	if err != nil {
		return err
	}
	if resp.Stopped {
		x.out("palaia is stopped on this computer; it has no blocks to compare.")
		return nil
	}
	differs := false
	for _, pf := range plan {
		content, ok := contentFor(resp, pf)
		if !ok {
			continue
		}
		want := ""
		if content != nil {
			want = normalize(*content)
		}
		raw, err := os.ReadFile(resolveLink(pf.path))
		if err != nil {
			if want != "" {
				differs = true
				x.out("%s does not exist; palaia's block would create it.", e.display(pf.path))
			}
			continue
		}
		s := scanBlock(string(raw))
		switch {
		case s.damaged:
			differs = true
			x.out("%s: its palaia markers are broken or doubled.", e.display(pf.path))
		case !s.found && want != "":
			differs = true
			x.out("%s has no palaia block.", e.display(pf.path))
		case s.found && normalize(s.inner) != want:
			differs = true
			x.out("--- palaia\n+++ %s (this computer)", e.display(pf.path))
			fmt.Fprint(x.env.Stdout, lineDiff(want, normalize(s.inner)))
		}
	}
	if !differs {
		x.out("Every file has palaia's block as palaia has it.")
	}
	return nil
}

// lineDiff is a plain line diff of a and b ("-" only in a, "+" only in b).
func lineDiff(a, b string) string {
	al, bl := splitLines(a), splitLines(b)
	n, m := len(al), len(bl)
	lcs := make([][]int, n+1)
	for i := range lcs {
		lcs[i] = make([]int, m+1)
	}
	for i := n - 1; i >= 0; i-- {
		for j := m - 1; j >= 0; j-- {
			if al[i] == bl[j] {
				lcs[i][j] = lcs[i+1][j+1] + 1
			} else {
				lcs[i][j] = max(lcs[i+1][j], lcs[i][j+1])
			}
		}
	}
	var out strings.Builder
	i, j := 0, 0
	for i < n || j < m {
		switch {
		case i < n && j < m && al[i] == bl[j]:
			out.WriteString("  " + al[i] + "\n")
			i++
			j++
		case j < m && (i == n || lcs[i][j+1] >= lcs[i+1][j]):
			out.WriteString("+ " + bl[j] + "\n")
			j++
		default:
			out.WriteString("- " + al[i] + "\n")
			i++
		}
	}
	return out.String()
}

func splitLines(s string) []string {
	if s == "" {
		return nil
	}
	return strings.Split(s, "\n")
}

// --- resolve ---

// expandPath reads a file argument: "~/" is the home folder, a relative path
// is from the working folder.
func expandPath(p places, arg string) string {
	if arg == "~" || strings.HasPrefix(arg, "~/") || strings.HasPrefix(arg, `~\`) {
		arg = filepath.Join(p.home, arg[1:])
	}
	if abs, err := filepath.Abs(arg); err == nil {
		return abs
	}
	return arg
}

// findTracked finds the file palaia keeps that arg names: first as a path
// (from the working folder, "~/" from home), among every file palaia keeps;
// only when none is that file, as the name `status` shows. A name that fits
// more than one file (two repos with folders of the same name) is refused
// with the full paths.
func (x *cmd) findTracked(l *Local, p places, arg string) (path string, hook bool, err error) {
	want := expandPath(p, arg)
	e := x.engine(l, p, true)
	type tracked struct {
		path string
		hook bool
	}
	var all []tracked
	for _, path := range sortedKeys(l.Files) {
		all = append(all, tracked{path, false})
	}
	for _, path := range sortedKeys(l.HookFiles) {
		all = append(all, tracked{path, true})
	}
	for _, t := range all {
		if t.path == want {
			return t.path, t.hook, nil
		}
	}
	for _, t := range all {
		if resolveLink(t.path) == resolveLink(want) {
			return t.path, t.hook, nil
		}
	}
	name := filepath.ToSlash(arg)
	var named []tracked
	for _, t := range all {
		if e.display(t.path) == arg || e.shortName(t.path) == name {
			named = append(named, t)
		}
	}
	switch len(named) {
	case 0:
		return "", false, fmt.Errorf("palaia keeps no block or hook entries in %s; `palaia agents status` lists the files it keeps", arg)
	case 1:
		return named[0].path, named[0].hook, nil
	}
	paths := make([]string, len(named))
	for i, t := range named {
		paths[i] = e.display(t.path)
	}
	return "", false, fmt.Errorf("%s names more than one file palaia keeps: %s; give the one you mean", arg, strings.Join(paths, ", "))
}

func (x *cmd) resolve(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("resolve", flag.ContinueOnError)
	take := fs.Bool("take-palaia", false, "")
	keep := fs.Bool("keep-mine", false, "")
	rest, err := parse(fs, args)
	if err != nil {
		return err
	}
	if len(rest) != 1 || *take == *keep {
		return errors.New("usage: palaia agents resolve FILE --take-palaia|--keep-mine")
	}
	p, err := currentPlaces()
	if err != nil {
		return err
	}
	unlock, err := lockLocal()
	if err != nil {
		return err
	}
	defer unlock()
	l, err := x.loadOwn()
	if err != nil {
		return err
	}
	path, isHook, err := x.findTracked(l, p, rest[0])
	if err != nil {
		return err
	}
	e := x.engine(l, p, false)
	if *keep {
		if isHook {
			l.HookFiles[path].Paused = true
			l.HookFiles[path].State = stPaused
		} else {
			l.Files[path].State, l.Files[path].Detail = stPaused, ""
		}
		if err := l.save(); err != nil {
			return err
		}
		x.out("palaia keeps your version of %s and leaves the file alone until `palaia agents resolve %s --take-palaia`.", e.display(path), e.display(path))
		x.reportBestEffort(ctx, l, p)
		return nil
	}
	if err := x.checkProgram(); err != nil {
		return err
	}
	sess, err := x.connect()
	if err != nil {
		return err
	}
	if _, err := sess.For(l); err != nil {
		return err
	}
	if isHook {
		l.HookFiles[path].Paused = false
	} else if l.Files[path].State == stPaused {
		l.Files[path].State = ""
	}
	if err := x.syncWith(ctx, l, p, sess, map[string]bool{path: true}, false); err != nil {
		return err
	}
	st, detail := "", ""
	if isHook {
		if hf := l.HookFiles[path]; hf != nil {
			st, detail = hf.State, hf.Detail
		} else {
			st = stInSync
		}
	} else if f := l.Files[path]; f != nil {
		st, detail = f.State, f.Detail
	}
	if st != stInSync {
		return fmt.Errorf("%s is %s: %s", e.display(path), orWord(stateWords[st], st), detail)
	}
	x.out("%s has palaia's version again.", e.display(path))
	return nil
}

// reportBestEffort tells the hub the local state when it can be reached;
// a failure only prints one line.
func (x *cmd) reportBestEffort(ctx context.Context, l *Local, p places) {
	if x.checkSignIn(l) != nil {
		return // no key is read for another sign-in's setup
	}
	sess, err := x.connect()
	if err != nil {
		return
	}
	hubc, err := sess.For(l)
	if err != nil {
		return // the hub signed in to now gets no word of another sign-in's setup
	}
	e := x.engine(l, p, false)
	if err := hubc.AgentsReport(ctx, e.report(e.plan())); err != nil {
		fmt.Fprintf(x.env.Stderr, "palaia: the hub could not be told this computer's state (%v); it is told at the next sync\n", err)
	}
}

// --- approve ---

var eventWords = map[string]string{
	"session_start": "when a session starts",
	"user_prompt":   "when you send a prompt",
	"pre_tool_use":  "before a tool is used",
	"post_tool_use": "after a tool is used",
	"stop":          "when the agent finishes its answer",
	"session_end":   "when a session ends",
}

// unique is list without repeated entries, in its order.
func unique(list []string) []string {
	var out []string
	for _, s := range list {
		if !contains(out, s) {
			out = append(out, s)
		}
	}
	return out
}

func (x *cmd) approve(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("approve", flag.ContinueOnError)
	yes := fs.Bool("yes", false, "")
	ids, err := parse(fs, args)
	if err != nil {
		return err
	}
	p, err := currentPlaces()
	if err != nil {
		return err
	}
	unlock, err := lockLocal()
	if err != nil {
		return err
	}
	defer unlock()
	l, err := x.loadOwn()
	if err != nil {
		return err
	}
	ids = unique(ids)
	for _, id := range ids {
		if l.Pending[id] == nil {
			return fmt.Errorf("no hook %q waits for approval here; `palaia agents status` lists the hooks", id)
		}
	}
	if len(ids) == 0 {
		ids = sortedKeys(l.Pending)
	}
	if len(ids) == 0 {
		x.out("No hook waits for your approval.")
		return nil
	}
	if !*yes && !x.env.Interactive {
		return errors.New("approving asks a question per hook; without a terminal give --yes (and the hook ids you approve)")
	}
	// prev is the version each newly approved hook replaces (nil: none).
	prev := map[string]*HookVersion{}
	for _, id := range ids {
		h := l.Pending[id]
		x.out("\nHook %q (%s), version %d", orWord(h.Name, id), id, h.Version)
		x.out("  runs:     %s (%s) in %s", orWord(eventWords[h.Event], h.Event), h.Event, fmtApps(h.Apps))
		if h.Matcher != "" {
			x.out("  matcher:  %s", h.Matcher)
		}
		x.out("  command:  %s", h.Command)
		x.out("  timeout:  %d s", h.TimeoutS)
		if a := l.Approved[id]; a != nil {
			x.out("  replaces version %d, which runs until then: %s", a.Version, a.Command)
		}
		ok := *yes
		if !ok {
			if ok, err = x.yesNo("Approve this command to run on this computer?", false); err != nil {
				return err
			}
		}
		if !ok {
			x.out("  Not approved; it keeps waiting.")
			continue
		}
		prev[id] = l.Approved[id]
		l.Approved[id] = h
		delete(l.Pending, id)
	}
	if len(prev) == 0 {
		return nil
	}
	if err := x.checkProgram(); err != nil {
		return err
	}
	x.adoptProgram(l)
	e := x.engine(l, p, false)
	failed := x.installApprovals(e, prev)
	if err := l.save(); err != nil {
		return err
	}
	if n := len(prev) - len(failed); n > 0 {
		x.out("\n%d hook(s) approved and written into the apps' hook settings.", n)
		for id := range prev {
			if h := l.Approved[id]; h != nil && !contains(failed, id) && l.Apps[appCodex] != nil && contains(h.Apps, appCodex) && appEvent(h.Event, appCodex) != "" {
				x.out("Codex runs a new or changed hook entry only after you trust it: open /hooks in Codex and trust palaia's entry.")
				break
			}
		}
	}
	x.reportBestEffort(ctx, l, p)
	if len(failed) > 0 {
		return fmt.Errorf("%d hook(s) could not be written into the apps' hook settings and keep waiting for approval", len(failed))
	}
	return nil
}

// installApprovals writes the newly approved versions (prev: the version
// each replaces, nil for none) into the apps' hook configs. A version
// counts as approved only once every config of its apps (and of the
// replaced version's) has palaia's entries as wanted: until then an old
// entry would start the new command on the old event or matcher. A version
// that could not be written goes back to waiting, the one it replaced is
// written back and keeps running; where that fails too, the hook runs
// nothing. It returns the ids that keep waiting.
func (x *cmd) installApprovals(e *engine, prev map[string]*HookVersion) []string {
	l := e.l
	e.syncAllHooks()
	// configsOf are the hook configs id has entries in, for the apps set up
	// here.
	configsOf := func(id string) []string {
		var apps []string
		if h := l.Approved[id]; h != nil {
			apps = append(apps, h.Apps...)
		}
		if h := l.Pending[id]; h != nil {
			apps = append(apps, h.Apps...)
		}
		if h := prev[id]; h != nil {
			apps = append(apps, h.Apps...)
		}
		var out []string
		for _, app := range AppIDs {
			if contains(apps, app) && l.Apps[app] != nil {
				out = append(out, e.p.hookFile(app))
			}
		}
		return out
	}
	// written: palaia's entries in the config are what it wants now (a
	// config with nothing of palaia's left has no record).
	written := func(path string) bool {
		hf := l.HookFiles[path]
		return hf == nil || hf.State == stInSync && !hf.Paused
	}
	var failed []string
	changed := map[string]bool{} // configs palaia wrote the new versions into
	for _, id := range sortedKeys(prev) {
		for _, path := range configsOf(id) {
			if written(path) {
				changed[path] = true
			} else if !contains(failed, id) {
				failed = append(failed, id)
			}
		}
	}
	if len(failed) == 0 {
		return nil
	}
	for _, id := range failed {
		h := l.Approved[id]
		l.Pending[id] = h
		if prev[id] != nil {
			l.Approved[id] = prev[id]
		} else {
			delete(l.Approved, id)
		}
		var why []string
		for _, path := range configsOf(id) {
			if hf := l.HookFiles[path]; !written(path) {
				why = append(why, fmt.Sprintf("%s is %s: %s", e.display(path), orWord(stateWords[hf.State], hf.State), hf.Detail))
			}
		}
		then := "nothing runs for it until then"
		if prev[id] != nil {
			then = fmt.Sprintf("version %d keeps running until then", prev[id].Version)
		}
		x.out("\nHook %q (%s) version %d is not approved yet, because palaia could not write it into the apps' hook settings (%s). Approve it again once that is fixed; %s.",
			orWord(h.Name, id), id, h.Version, strings.Join(why, "; "), then)
	}
	// Configs that got a new version written take the old one back. One
	// that does not keep the old version: its hook runs nothing.
	e.syncAllHooks()
	for _, id := range failed {
		if l.Approved[id] == nil {
			continue
		}
		for _, path := range configsOf(id) {
			if changed[path] && !written(path) {
				x.out("palaia could not write version %d of hook %q back into %s either, so the hook runs nothing until you approve it again.", l.Approved[id].Version, id, e.display(path))
				delete(l.Approved, id)
				break
			}
		}
	}
	return failed
}

// --- repo ---

func (x *cmd) repo(ctx context.Context, args []string) error {
	if len(args) == 0 || (args[0] != "add" && args[0] != "remove") {
		return errors.New("usage: palaia agents repo add [FOLDER] [--yes] | repo remove [FOLDER]")
	}
	fs := flag.NewFlagSet("repo", flag.ContinueOnError)
	yes := fs.Bool("yes", false, "")
	rest, err := parse(fs, args[1:])
	if err != nil {
		return err
	}
	if len(rest) > 1 {
		return fmt.Errorf("unexpected argument %q", rest[1])
	}
	folder := "."
	if len(rest) == 1 {
		folder = rest[0]
	}
	p, err := currentPlaces()
	if err != nil {
		return err
	}
	folder = expandPath(p, folder)
	if args[0] == "add" {
		return x.repoAdd(ctx, p, folder, *yes)
	}
	return x.repoRemove(ctx, p, folder)
}

func (x *cmd) repoAdd(ctx context.Context, p places, folder string, yes bool) error {
	root := findRepoRoot(folder)
	if root == "" {
		return fmt.Errorf("%s is not inside a git repo", folder)
	}
	if err := x.checkProgram(); err != nil {
		return err
	}
	sess, err := x.connect()
	if err != nil {
		return err
	}
	unlock, err := lockLocal()
	if err != nil {
		return err
	}
	defer unlock()
	l, err := loadFor(sess)
	if err != nil {
		return err
	}
	if r := l.repo(root); r != nil {
		r.Remotes = repoRemotes(root)
		x.out("%s is registered already.", homeRel(p.home, root))
	} else {
		l.Repos = append(l.Repos, Repo{Path: root, Key: repoKey(root), Remotes: repoRemotes(root)})
		sort.Slice(l.Repos, func(i, j int) bool { return l.Repos[i].Path < l.Repos[j].Path })
	}
	if err := x.askConsent(l, p, root, x.env.Interactive && !yes, yes); err != nil {
		return err
	}
	if err := l.save(); err != nil {
		return err
	}
	if err := x.doSync(ctx, l, p, sess, false); err != nil {
		return fmt.Errorf("the repo is registered, but the sync failed: %v; run `palaia agents sync` once the hub can be reached", err)
	}
	r := l.repo(root)
	remotes := "no remote, so palaia cannot tell its project"
	if len(r.Remotes) > 0 {
		remotes = "remotes " + strings.Join(r.Remotes, ", ")
	}
	x.out("Registered %s (%s).", homeRel(p.home, root), remotes)
	x.printSummary(l, p)
	return nil
}

func (x *cmd) repoRemove(ctx context.Context, p places, folder string) error {
	unlock, err := lockLocal()
	if err != nil {
		return err
	}
	defer unlock()
	l, err := loadSetUp()
	if err != nil {
		return err
	}
	r := l.repo(folder)
	if r == nil {
		if root := findRepoRoot(folder); root != "" {
			r = l.repo(root)
		}
	}
	if r == nil {
		return fmt.Errorf("%s is not a registered repo", folder)
	}
	key, root := r.Key, r.Path
	e := x.engine(l, p, false)
	left := x.removeFiles(e, func(path string, f *FileState) bool { return f.Repo == key && filepath.Dir(path) == root })
	for i := range l.Repos {
		if l.Repos[i].Path == root {
			l.Repos = append(l.Repos[:i], l.Repos[i+1:]...)
			break
		}
	}
	delete(l.FolderProjects, root)
	if err := l.save(); err != nil {
		return err
	}
	x.out("palaia no longer writes into %s.", homeRel(p.home, root))
	x.printLeft(e, left)
	x.reportBestEffort(ctx, l, p)
	return nil
}

// removeFiles takes palaia's blocks out of the files match picks, also
// changed ones, and forgets them. It returns the ones it had to leave.
func (x *cmd) removeFiles(e *engine, match func(string, *FileState) bool) []string {
	var left []string
	for _, path := range sortedKeys(e.l.Files) {
		f := e.l.Files[path]
		if !match(path, f) {
			continue
		}
		if f.State == stChanged || f.State == stPaused {
			x.out("Note: your changes inside palaia's block in %s go with the block.", e.display(path))
		}
		if !e.removeFile(path, f, true) {
			left = append(left, path)
		}
		delete(e.l.Files, path)
	}
	return left
}

func (x *cmd) printLeft(e *engine, left []string) {
	for _, path := range left {
		x.out("Left alone: %s (%s). Take palaia's block out by hand.", e.display(path), "its markers are broken or it could not be read")
	}
}

// --- remove ---

func (x *cmd) remove(ctx context.Context, args []string) error {
	fs := flag.NewFlagSet("remove", flag.ContinueOnError)
	var apps appList
	fs.Var(&apps, "app", "")
	rest, err := parse(fs, args)
	if err != nil {
		return err
	}
	if len(rest) > 0 {
		return fmt.Errorf("unexpected argument %q", rest[0])
	}
	p, err := currentPlaces()
	if err != nil {
		return err
	}
	unlock, err := lockLocal()
	if err != nil {
		return err
	}
	defer unlock()
	l, err := loadLocal()
	if err != nil {
		return err
	}
	if l == nil {
		x.out("palaia has set up nothing here.")
		return nil
	}
	// What was set up for another sign-in is taken out here all the same;
	// only the hub signed in to now is not told about it. Whether it is the
	// sign-in agents.json belongs to is decided by the one read of the
	// sign-in the hub client comes from, right before anything is sent: a
	// sign-in elsewhere while this runs gets no word of it.
	if x.env.Program != "" {
		x.adoptProgram(l)
	}
	e := x.engine(l, p, false)
	if e.program == "" {
		e.program = l.Program
	}
	all := len(apps) == 0
	if !all {
		all = true
		for app := range l.Apps {
			if !contains(apps, app) {
				all = false
			}
		}
	}
	if all {
		left := x.removeFiles(e, func(string, *FileState) bool { return true })
		for _, path := range sortedKeys(l.HookFiles) {
			hf := l.HookFiles[path]
			hf.Paused = false
			if e.applyHooks(path, hf, nil, true) {
				left = append(left, path)
			}
		}
		if err := deleteLocal(); err != nil {
			return err
		}
		x.out("palaia took its blocks, its hook entries and the files it created out of this computer, and forgot its choices, approvals and saved briefings here.")
		x.printLeft(e, left)
		if x.checkSignIn(l) != nil {
			return nil // no key is read for another sign-in's setup
		}
		if sess, err := x.connect(); err == nil {
			if hubc, err := sess.For(l); err == nil {
				_ = hubc.AgentsReport(ctx, &hub.AgentsReport{Apps: []hub.AgentsApp{}, Files: []hub.AgentsFileReport{}, Hooks: []hub.AgentsHookReport{}})
			}
		}
		return nil
	}
	for _, app := range apps {
		if l.Apps[app] == nil {
			continue
		}
		delete(l.Apps, app)
		for k := range l.Briefings {
			if strings.HasPrefix(k, app+"|") {
				delete(l.Briefings, k)
			}
		}
	}
	served := map[string]bool{}
	for _, pf := range e.plan() {
		served[pf.path] = true
	}
	left := x.removeFiles(e, func(path string, _ *FileState) bool { return !served[path] })
	for _, path := range sortedKeys(l.HookFiles) {
		hf := l.HookFiles[path]
		if l.Apps[hf.App] != nil {
			continue
		}
		hf.Paused = false
		if e.applyHooks(path, hf, nil, true) {
			left = append(left, path)
		} else {
			delete(l.HookFiles, path)
		}
	}
	if err := l.save(); err != nil {
		return err
	}
	x.out("palaia no longer serves %s here.", fmtApps(apps))
	x.printLeft(e, left)
	// Files the remaining apps share (GEMINI.md) get their new content at
	// the next sync; one now when the hub can be reached and is the one
	// agents.json belongs to.
	if x.checkSignIn(l) != nil {
		return nil // no key is read for another sign-in's setup
	}
	sess, err := x.connect()
	if err != nil || x.checkProgram() != nil {
		return nil
	}
	if _, err := sess.For(l); err != nil {
		return nil
	}
	if err := x.doSync(ctx, l, p, sess, true); err != nil {
		x.out("Files shared with the other apps are updated at the next `palaia agents sync`.")
	}
	return nil
}
