package agents

import (
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/hub"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// File and hook states, as reported to the hub and shown by `status`.
const (
	stInSync       = "in_sync"
	stChanged      = "changed"
	stRemoved      = "removed"
	stPaused       = "paused"
	stDamaged      = "damaged"
	stDeclined     = "declined"
	stError        = "error"
	stApproved     = "approved"
	stWaiting      = "waiting"
	stNotSupported = "not_supported"
)

// validHookID: a hook id goes into a command line an app runs, so only
// these characters are accepted from the hub.
var validHookID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`)

// engine applies what the hub sent to this computer's files.
type engine struct {
	l       *Local
	p       places
	program string
	dryRun  bool
	out     io.Writer // what a dry run would do, and notices
	now     func() time.Time
	// take names the files `resolve --take-palaia` writes palaia's version
	// into, whatever was changed there.
	take map[string]bool
}

// plannedFile is one agent file palaia serves now.
type plannedFile struct {
	path         string
	slot         string
	level        string // "user" or "project"
	repo         *Repo
	apps         []string
	includeRules bool
	includeText  bool
}

func (e *engine) plan() []plannedFile {
	var out []plannedFile
	for _, u := range slotsFor(e.l.Apps, false) {
		out = append(out, plannedFile{path: e.p.userSlotPath(u.slot), slot: u.slot, level: "user", apps: u.apps, includeRules: u.includeRules, includeText: u.includeText})
	}
	for i := range e.l.Repos {
		r := &e.l.Repos[i]
		for _, u := range slotsFor(e.l.Apps, true) {
			out = append(out, plannedFile{path: filepath.Join(r.Path, projectSlotFile(u.slot)), slot: u.slot, level: "project", repo: r, apps: u.apps, includeRules: u.includeRules, includeText: u.includeText})
		}
	}
	return out
}

func (e *engine) appsList() []hub.AgentsApp {
	out := []hub.AgentsApp{}
	for _, app := range AppIDs {
		if c := e.l.Apps[app]; c != nil {
			out = append(out, hub.AgentsApp{App: app, Mode: c.Mode, Files: c.Files})
		}
	}
	return out
}

func slotRequest(pf plannedFile) hub.AgentsSlotRequest {
	return hub.AgentsSlotRequest{Slot: pf.slot, Apps: append([]string{}, pf.apps...), IncludeRules: pf.includeRules, IncludeText: pf.includeText}
}

// request is the sync request for the plan.
func (e *engine) request(plan []plannedFile) *hub.AgentsSyncRequest {
	req := &hub.AgentsSyncRequest{Revision: e.l.Revision, Apps: e.appsList(), UserSlots: []hub.AgentsSlotRequest{}, Repos: []hub.AgentsRepoRequest{}}
	repos := map[string]int{}
	for i := range e.l.Repos {
		r := e.l.Repos[i]
		repos[r.Key] = len(req.Repos)
		req.Repos = append(req.Repos, hub.AgentsRepoRequest{Repo: r.Key, Path: r.Path, Remotes: append([]string{}, r.Remotes...), Slots: []hub.AgentsSlotRequest{}})
	}
	for _, pf := range plan {
		if pf.repo == nil {
			req.UserSlots = append(req.UserSlots, slotRequest(pf))
			continue
		}
		i := repos[pf.repo.Key]
		req.Repos[i].Slots = append(req.Repos[i].Slots, slotRequest(pf))
	}
	return req
}

// contentFor finds the hub's content for a planned file; ok false when the
// hub did not mention the slot at all (then the file is left as it is).
func contentFor(resp *hub.AgentsSync, pf plannedFile) (content *string, ok bool) {
	if pf.repo == nil {
		for _, s := range resp.UserSlots {
			if s.Slot == pf.slot {
				return s.Content, true
			}
		}
		return nil, false
	}
	for _, r := range resp.Repos {
		if r.Repo != pf.repo.Key {
			continue
		}
		for _, s := range r.Slots {
			if s.Slot == pf.slot {
				return s.Content, true
			}
		}
	}
	return nil, false
}

// display is a path as people read it: home-relative for user files,
// "<repo folder>/<file>" for repo files, home-relative too when another
// registered repo has a folder of the same name (it names one file only).
func (e *engine) display(path string) string {
	if short := e.shortName(path); short != "" && !e.sharedRepoName(filepath.Dir(path)) {
		return short
	}
	return homeRel(e.p.home, path)
}

// shortName is "<repo folder>/<file>" for a file in a registered repo, ""
// for any other file.
func (e *engine) shortName(path string) string {
	if e.l.repo(filepath.Dir(path)) == nil {
		return ""
	}
	return filepath.Base(filepath.Dir(path)) + "/" + filepath.Base(path)
}

// sharedRepoName: another registered repo's folder has the same name as
// the repo at root.
func (e *engine) sharedRepoName(root string) bool {
	for _, r := range e.l.Repos {
		if r.Path != root && filepath.Base(r.Path) == filepath.Base(root) {
			return true
		}
	}
	return false
}

func homeRel(home, path string) string {
	if rel, err := filepath.Rel(home, path); err == nil && !strings.HasPrefix(rel, "..") && !filepath.IsAbs(rel) {
		return "~/" + filepath.ToSlash(rel)
	}
	return path
}

// resolveLink is the file a path names: palaia writes through a link to
// its target (a dotfile manager's link stays a link).
func resolveLink(path string) string {
	if t, err := filepath.EvalSymlinks(path); err == nil {
		return t
	}
	return path
}

func (e *engine) note(format string, args ...any) {
	if e.out != nil {
		fmt.Fprintf(e.out, format+"\n", args...)
	}
}

// writeFile replaces a file in one step, keeping its mode.
func (e *engine) writeFile(path, text string, what string) error {
	if e.dryRun {
		e.note("would %s %s", what, e.display(path))
		return nil
	}
	mode := os.FileMode(0o644)
	if info, err := os.Stat(path); err == nil {
		mode = info.Mode().Perm()
	}
	return state.WriteFileAtomic(path, []byte(text), mode)
}

func (e *engine) deleteFile(path string, dirs []string) error {
	if e.dryRun {
		e.note("would delete %s", e.display(path))
		return nil
	}
	if err := state.Remove(path); err != nil {
		return err
	}
	removeDirs(dirs)
	return nil
}

// removeDirs removes the folders palaia created, deepest first, each only
// when it is empty.
func removeDirs(dirs []string) {
	for i := len(dirs) - 1; i >= 0; i-- {
		_ = os.Remove(dirs[i])
	}
}

// makeParents creates the missing folders above a new file and returns
// them, outermost first, so they can go again with the file.
func (e *engine) makeParents(dir string) ([]string, error) {
	var missing []string
	for d := dir; !exists(d); d = filepath.Dir(d) {
		if filepath.Dir(d) == d {
			break
		}
		missing = append([]string{d}, missing...)
	}
	if e.dryRun || len(missing) == 0 {
		return missing, nil
	}
	for _, d := range missing {
		if err := os.Mkdir(d, 0o755); err != nil && !errors.Is(err, fs.ErrExist) {
			return nil, err
		}
	}
	return missing, nil
}

// refreshRemotes reads the registered repos' remotes again, so a sync asks
// for the project a repo belongs to now, as the session-start hook does. A
// repo that cannot be read now (its drive is not mounted) keeps the ones
// read last.
func (e *engine) refreshRemotes() {
	for i := range e.l.Repos {
		if remotes, err := readRemotes(e.l.Repos[i].Path); err == nil {
			e.l.Repos[i].Remotes = remotes
		}
	}
}

func strPtr(s string) *string { return &s }

// syncFile brings one agent file to the hub's content (nil: palaia has
// nothing for it). take is `resolve --take-palaia`: palaia's block replaces
// a changed one, comes back where it was removed, and a paused or declined
// file is written again.
func (e *engine) syncFile(pf plannedFile, f *FileState, content *string, take bool) {
	f.Slot, f.Level = pf.slot, pf.level
	if pf.repo != nil {
		f.Repo = pf.repo.Key
	}
	f.Detail = ""
	if f.State == stPaused && !take {
		return
	}
	if content != nil && strings.TrimSpace(*content) == "" {
		content = nil
	}
	if content != nil && hasMarkerLine(*content) {
		f.State, f.Detail = stError, "palaia's text for this file contains a marker line, so it was not written"
		return
	}
	real := resolveLink(pf.path)
	raw, err := os.ReadFile(real)
	missing := errors.Is(err, fs.ErrNotExist)
	if err != nil && !missing {
		f.State, f.Detail = stError, err.Error()
		return
	}
	fail := func(err error) { f.State, f.Detail = stError, err.Error() }
	if missing {
		switch {
		case content == nil:
			f.LastWritten, f.CreatedByPalaia, f.Separator = "", false, nil
			f.State = stInSync
			e.dropExclude(f)
		case f.LastWritten != "" && !take:
			f.State, f.Detail = stRemoved, "the file was deleted here; `palaia agents resolve "+e.display(pf.path)+" --take-palaia` brings palaia's block back"
		default:
			dirs, err := e.makeParents(filepath.Dir(real))
			if err != nil {
				fail(err)
				return
			}
			if err := e.writeFile(real, renderBlock(*content, "\n"), "create"); err != nil {
				removeDirs(dirs)
				fail(err)
				return
			}
			f.CreatedByPalaia, f.CreatedDirs, f.Separator = true, dirs, strPtr("")
			f.LastWritten, f.State = contentSHA(*content), stInSync
			if pf.repo != nil && !e.dryRun {
				if err := addExclude(pf.repo.Path, filepath.Base(pf.path), f); err != nil {
					f.Detail = "could not add it to the repo's .git/info/exclude: " + err.Error()
				}
			}
		}
		return
	}
	text := string(raw)
	s := scanBlock(text)
	if s.damaged {
		f.State, f.Detail = stDamaged, "its palaia markers are broken or doubled; palaia leaves the file alone until they are fixed by hand"
		return
	}
	if content == nil {
		if !s.found {
			f.LastWritten, f.State = "", stInSync
			return
		}
		if f.LastWritten != "" && contentSHA(s.inner) != f.LastWritten && !take {
			f.State, f.Detail = stChanged, "palaia's block was changed here and palaia has nothing for this file any more; delete the block by hand or run `palaia agents resolve "+e.display(pf.path)+" --take-palaia`"
			return
		}
		if err := e.cut(pf.path, real, text, s, f); err != nil {
			fail(err)
			return
		}
		f.State = stInSync
		return
	}
	want := contentSHA(*content)
	if !s.found {
		switch {
		case f.LastWritten != "" && !take:
			f.State, f.Detail = stRemoved, "palaia's block was removed here and is not added again; `palaia agents resolve "+e.display(pf.path)+" --take-palaia` brings it back"
			return
		case !f.CreatedByPalaia && f.Consent != "yes" && !take:
			f.State = stDeclined
			if f.Consent == "" {
				f.Detail = "palaia has not asked yet whether it may add its block to this file; run `palaia agents setup`"
			} else {
				f.Detail = "you chose not to let palaia add its block to this file"
			}
			return
		}
		next, sep := appendBlock(text, *content)
		if err := e.writeFile(real, next, "add palaia's block to"); err != nil {
			fail(err)
			return
		}
		if take && !f.CreatedByPalaia {
			f.Consent = "yes"
		}
		f.Separator, f.LastWritten, f.State = &sep, want, stInSync
		return
	}
	cur := contentSHA(s.inner)
	if cur == want {
		f.LastWritten, f.State = want, stInSync
		return
	}
	if f.LastWritten != "" && cur != f.LastWritten && !take {
		f.State, f.Detail = stChanged, "palaia's block was changed here; `palaia agents diff` shows how, `palaia agents resolve "+e.display(pf.path)+" --take-palaia` or `--keep-mine` decides"
		return
	}
	if err := e.writeFile(real, replaceBlock(text, s, *content), "update palaia's block in"); err != nil {
		fail(err)
		return
	}
	if take && !f.CreatedByPalaia && f.Consent != "yes" {
		f.Consent = "yes"
	}
	f.LastWritten, f.State = want, stInSync
}

// cut removes palaia's block from a file; a file palaia created goes when
// nothing else is left in it, and with it its info/exclude line.
func (e *engine) cut(path, real, text string, s blockScan, f *FileState) error {
	sep, known := "", false
	if f.Separator != nil {
		sep, known = *f.Separator, true
	}
	next := cutBlock(text, s, sep, known)
	if f.CreatedByPalaia && strings.TrimSpace(next) == "" {
		if err := e.deleteFile(real, f.CreatedDirs); err != nil {
			return err
		}
		f.CreatedByPalaia, f.CreatedDirs = false, nil
	} else if err := e.writeFile(real, next, "remove palaia's block from"); err != nil {
		return err
	}
	f.LastWritten, f.Separator = "", nil
	e.dropExclude(f)
	return nil
}

func (e *engine) dropExclude(f *FileState) {
	if e.dryRun || f.ExcludedInGit == "" || takeOverExclude(e.l.Files, f) {
		return
	}
	if err := removeExclude(f); err != nil {
		e.note("palaia could not take its line out of %s: %v", f.ExcludedInGit, err)
	}
}

// removeFile takes palaia's block out of a file for good (`remove`, a stop,
// an app or repo no longer served). force removes a block changed by hand
// too (the person asked for it); without force such a block stays and is
// reported. done is false when something of palaia's was left.
func (e *engine) removeFile(path string, f *FileState, force bool) (done bool) {
	real := resolveLink(path)
	raw, err := os.ReadFile(real)
	if errors.Is(err, fs.ErrNotExist) {
		f.LastWritten, f.CreatedByPalaia, f.Separator = "", false, nil
		e.dropExclude(f)
		return true
	}
	if err != nil {
		f.State, f.Detail = stError, err.Error()
		return false
	}
	text := string(raw)
	s := scanBlock(text)
	switch {
	case s.damaged:
		f.State, f.Detail = stDamaged, "its palaia markers are broken or doubled, so palaia left it alone"
		return false
	case !s.found:
		if f.CreatedByPalaia && strings.TrimSpace(text) == "" {
			if err := e.deleteFile(real, f.CreatedDirs); err != nil {
				f.State, f.Detail = stError, err.Error()
				return false
			}
		}
		f.LastWritten, f.CreatedByPalaia, f.Separator = "", false, nil
		e.dropExclude(f)
		return true
	case !force && f.LastWritten != "" && contentSHA(s.inner) != f.LastWritten:
		f.State, f.Detail = stChanged, "palaia's block was changed here, so palaia left it in place"
		return false
	}
	if err := e.cut(path, real, text, s, f); err != nil {
		f.State, f.Detail = stError, err.Error()
		return false
	}
	return true
}

// --- hooks ---

// desiredHooks is what palaia writes into app's hook config: the briefing
// hook (hook mode) and every approved hook for the app, in a fixed order.
// unsupported lists the approved hooks whose event the app lacks.
func (e *engine) desiredHooks(app string) (specs []hookSpec, unsupported []string) {
	c := e.l.Apps[app]
	if c == nil || e.l.Stopped {
		return nil, nil
	}
	unit := 1
	if app == appGemini {
		unit = 1000 // Gemini CLI takes milliseconds
	}
	if c.Mode == modeHook {
		specs = append(specs, hookSpec{id: "briefing", event: "SessionStart", matcher: sessionMatcher(app),
			command: hookCommand(e.program, "briefing --app "+app), timeout: briefingTimeout * unit})
	}
	ids := make([]string, 0, len(e.l.Approved))
	for id := range e.l.Approved {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		h := e.l.Approved[id]
		if !contains(h.Apps, app) || !validHookID.MatchString(id) || h.ID != id {
			continue
		}
		ev := appEvent(h.Event, app)
		if ev == "" {
			unsupported = append(unsupported, id)
			continue
		}
		// The entry names the app and the approved version it is written
		// for, so it can only ever start that version's command in that app.
		specs = append(specs, hookSpec{id: id, event: ev, matcher: h.Matcher, command: hookCommand(e.program, hookEntryArgs(h, app)), timeout: max(h.TimeoutS, 1) * unit})
	}
	return specs, unsupported
}

func contains(list []string, s string) bool {
	for _, x := range list {
		if x == s {
			return true
		}
	}
	return false
}

// syncHookFile brings app's hook config to specs. Entries changed by hand
// are kept and reported unless force; a config that is not valid JSON is
// left alone. It returns false when the config record can be dropped
// (nothing of palaia's is left in it).
func (e *engine) syncHookFile(app string, specs []hookSpec, force bool) (keep bool) {
	path := e.p.hookFile(app)
	hf := e.l.HookFiles[path]
	if hf == nil {
		hf = &HookFileState{App: app}
	}
	keep = e.applyHooks(path, hf, specs, force)
	if keep {
		e.l.HookFiles[path] = hf
	} else {
		delete(e.l.HookFiles, path)
	}
	return keep
}

func (e *engine) applyHooks(path string, hf *HookFileState, specs []hookSpec, force bool) bool {
	ed := hookEditor{app: hf.App, programs: e.l.programs(e.program)}
	if hf.Paused && !force {
		return true
	}
	real := resolveLink(path)
	hf.Detail = ""
	raw, err := os.ReadFile(real)
	missing := errors.Is(err, fs.ErrNotExist)
	if err != nil && !missing {
		hf.State, hf.Detail = stError, err.Error()
		return true
	}
	text := string(raw)
	if missing {
		if len(specs) == 0 {
			return false
		}
		if hf.LastWritten != "" && !force {
			hf.State, hf.Detail = stChanged, "the file was deleted here; `palaia agents resolve "+e.display(path)+" --take-palaia` writes palaia's hooks again"
			return true
		}
		text = "{}\n"
	} else if strings.TrimSpace(text) == "" {
		hf.State, hf.Detail = stDamaged, "the file is empty, which is not valid JSON; palaia leaves it alone"
		return true
	}
	cur, err := ed.ownedSHA(text)
	if err != nil {
		hf.State, hf.Detail = stDamaged, err.Error()+"; palaia leaves it alone"
		return true
	}
	wantText, _, _ := ed.add("{}", specs)
	want, _ := ed.ownedSHA(wantText)
	if !missing && cur == want {
		hf.LastWritten, hf.State = want, stInSync
		return want != "" || hf.CreatedByPalaia
	}
	if !missing && hf.LastWritten != "" && cur != hf.LastWritten && ed.fileOrderSHA(text) != hf.LastWritten && !force {
		hf.State, hf.Detail = stChanged, "palaia's hook entries were changed here; `palaia agents resolve "+e.display(path)+" --take-palaia` or `--keep-mine` decides"
		return true
	}
	next, err := ed.strip(text, hf.AddedHooksKey)
	if err != nil {
		hf.State, hf.Detail = stDamaged, err.Error()
		return true
	}
	added := false
	if len(specs) > 0 {
		if next, added, err = ed.add(next, specs); err != nil {
			hf.State, hf.Detail = stDamaged, err.Error()+"; palaia leaves it alone"
			return true
		}
	}
	if root, err := parseRoot(next); err == nil {
		h, _ := root.member("hooks")
		hf.AddedHooksKey = h != nil && (hf.AddedHooksKey || added)
	}
	created := hf.CreatedByPalaia || missing
	if created && emptyObject(next) {
		if !missing {
			if err := e.deleteFile(real, hf.CreatedDirs); err != nil {
				hf.State, hf.Detail = stError, err.Error()
				return true
			}
		}
		return false
	}
	if missing {
		dirs, err := e.makeParents(filepath.Dir(real))
		if err != nil {
			hf.State, hf.Detail = stError, err.Error()
			return true
		}
		hf.CreatedByPalaia, hf.CreatedDirs = true, dirs
	}
	if next != text || missing {
		if err := e.writeFile(real, next, "write palaia's hooks into"); err != nil {
			if missing && !e.dryRun {
				removeDirs(hf.CreatedDirs)
				hf.CreatedByPalaia, hf.CreatedDirs = false, nil
			}
			hf.State, hf.Detail = stError, err.Error()
			return true
		}
	}
	hf.LastWritten, hf.State = want, stInSync
	return want != "" || hf.CreatedByPalaia
}

// syncAllHooks writes every set-up app's hook config, and takes palaia's
// entries out of the configs of apps no longer set up.
func (e *engine) syncAllHooks() {
	for _, app := range AppIDs {
		if e.l.Apps[app] == nil {
			continue
		}
		specs, _ := e.desiredHooks(app)
		e.syncHookFile(app, specs, e.take[e.p.hookFile(app)])
	}
	for path, hf := range e.l.HookFiles {
		if e.l.Apps[hf.App] == nil || path != e.p.hookFile(hf.App) {
			if !e.applyHooks(path, hf, nil, false) {
				delete(e.l.HookFiles, path)
			}
		}
	}
}

// updateApprovals takes the hub's hook list: a new or changed version waits
// for approval (the approved one keeps running), a hook the hub no longer
// has is forgotten here, with its approval.
func (e *engine) updateApprovals(hooks []hub.AgentsHook) {
	seen := map[string]bool{}
	for _, h := range hooks {
		if !validHookID.MatchString(h.ID) {
			e.note("palaia skipped a hook with the id %q, which it cannot use in a command line", h.ID)
			continue
		}
		seen[h.ID] = true
		hv := &HookVersion{ID: h.ID, Name: h.Name, Event: h.Event, Matcher: h.Matcher, Command: h.Command,
			TimeoutS: h.TimeoutS, Apps: append([]string{}, h.Apps...), Version: h.Version, SHA: h.SHA}
		if a := e.l.Approved[h.ID]; a != nil && a.fingerprint() == hv.fingerprint() {
			a.Name, a.Version, a.SHA = hv.Name, hv.Version, hv.SHA
			delete(e.l.Pending, h.ID)
			continue
		}
		relevant := false
		for _, app := range hv.Apps {
			if e.l.Apps[app] != nil {
				relevant = true
			}
		}
		if !relevant {
			// The new version is for none of the apps here: nothing to
			// approve, and the old one must not keep running in an app
			// the owner took it away from.
			delete(e.l.Pending, h.ID)
			delete(e.l.Approved, h.ID)
			continue
		}
		e.l.Pending[h.ID] = hv
	}
	for id := range e.l.Approved {
		if !seen[id] {
			delete(e.l.Approved, id)
		}
	}
	for id := range e.l.Pending {
		if !seen[id] {
			delete(e.l.Pending, id)
		}
	}
}

// apply takes a sync answer: blocks, hooks, or a stop.
func (e *engine) apply(plan []plannedFile, resp *hub.AgentsSync) {
	if resp.Stopped {
		e.stop()
		return
	}
	e.l.Stopped = false
	served := map[string]bool{}
	for _, pf := range plan {
		served[pf.path] = true
		f := e.l.Files[pf.path]
		if f == nil {
			f = &FileState{}
			e.l.Files[pf.path] = f
		}
		content, ok := contentFor(resp, pf)
		if !ok {
			continue
		}
		e.syncFile(pf, f, content, e.take[pf.path])
	}
	for _, r := range resp.Repos {
		for i := range e.l.Repos {
			if e.l.Repos[i].Key == r.Repo {
				id := ""
				if r.Project != nil {
					id = r.Project.ID
				}
				e.l.rememberFolder(e.l.Repos[i].Path, id, e.l.Repos[i].Remotes, e.now())
			}
		}
	}
	e.dropUnserved(served, false)
	e.updateApprovals(resp.Hooks)
	e.syncAllHooks()
}

// dropUnserved takes palaia's block out of files it no longer serves (an
// app or repo removed, Antigravity moved to another shared file).
func (e *engine) dropUnserved(served map[string]bool, force bool) {
	for path, f := range e.l.Files {
		if served[path] {
			continue
		}
		if e.removeFile(path, f, force) {
			delete(e.l.Files, path)
		}
	}
}

// stop removes everything palaia put on this computer and keeps the
// choices, so a later sync can put it back. The approvals go: after
// "Resume" every hook waits for a person here again.
func (e *engine) stop() {
	e.l.Stopped = true
	for path, f := range e.l.Files {
		if e.removeFile(path, f, false) {
			f.State, f.Detail = stInSync, ""
		}
	}
	for path, hf := range e.l.HookFiles {
		if !e.applyHooks(path, hf, nil, false) {
			delete(e.l.HookFiles, path)
		}
	}
	e.l.Approved, e.l.Pending = map[string]*HookVersion{}, map[string]*HookVersion{}
	e.l.Briefings, e.l.FolderProjects = map[string]*CachedBriefing{}, map[string]*FolderProject{}
}

// report is what the hub is told after a sync.
func (e *engine) report(plan []plannedFile) *hub.AgentsReport {
	r := &hub.AgentsReport{Apps: e.appsList(), Files: []hub.AgentsFileReport{}, Hooks: []hub.AgentsHookReport{}}
	if e.l.Revision != nil {
		r.Revision = *e.l.Revision
	}
	for _, pf := range plan {
		f := e.l.Files[pf.path]
		if f == nil || f.State == "" {
			continue
		}
		if e.l.Stopped && f.State != stChanged && f.State != stDamaged {
			continue
		}
		fr := hub.AgentsFileReport{Slot: pf.slot, Level: pf.level, Apps: append([]string{}, pf.apps...), Path: e.display(pf.path), State: f.State, Detail: f.Detail}
		if pf.repo != nil {
			fr.Repo = filepath.Base(pf.repo.Path)
		}
		r.Files = append(r.Files, fr)
	}
	if e.l.Stopped {
		return r
	}
	for _, app := range AppIDs {
		c := e.l.Apps[app]
		if c == nil {
			continue
		}
		hf := e.l.HookFiles[e.p.hookFile(app)]
		fileState, detail := "", ""
		switch {
		case hf != nil && hf.Paused:
			fileState = stChanged // the person keeps their own entries
		case hf != nil && (hf.State == stChanged || hf.State == stDamaged):
			fileState = hf.State
		case hf != nil && hf.State == stError:
			fileState, detail = stError, hf.Detail // palaia's entries are not in it
		}
		if c.Mode == modeHook {
			st := stApproved
			if fileState != "" {
				st = fileState
			}
			r.Hooks = append(r.Hooks, hub.AgentsHookReport{ID: "briefing", App: app, State: st, Detail: detail})
		}
		_, unsupported := e.desiredHooks(app)
		for _, id := range e.hookIDs() {
			a, p := e.l.Approved[id], e.l.Pending[id]
			if (a == nil || !contains(a.Apps, app)) && (p == nil || !contains(p.Apps, app)) {
				continue
			}
			hr := hub.AgentsHookReport{ID: id, App: app}
			if a != nil {
				v := a.Version
				hr.ApprovedVersion = &v
			}
			if p != nil {
				v := p.Version
				hr.PendingVersion = &v
			}
			event := ""
			if p != nil {
				event = p.Event
			} else {
				event = a.Event
			}
			switch {
			case appEvent(event, app) == "" || contains(unsupported, id):
				hr.State = stNotSupported
			case fileState != "":
				hr.State, hr.Detail = fileState, detail
			case p != nil:
				hr.State = stWaiting
			default:
				hr.State = stApproved
			}
			r.Hooks = append(r.Hooks, hr)
		}
	}
	return r
}

func (e *engine) hookIDs() []string {
	set := map[string]bool{}
	for id := range e.l.Approved {
		set[id] = true
	}
	for id := range e.l.Pending {
		set[id] = true
	}
	out := make([]string, 0, len(set))
	for id := range set {
		out = append(out, id)
	}
	sort.Strings(out)
	return out
}

func timePtr(t time.Time) *time.Time { return &t }
