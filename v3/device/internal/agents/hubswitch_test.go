package agents

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
)

// setUpWithRepo sets up Claude Code and Codex for hub A with a registered
// repo, and returns the repo's folder.
func setUpWithRepo(t *testing.T, w *world) string {
	t.Helper()
	for _, dir := range []string{w.claude, w.codex} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	repo := makeRepo(t, filepath.Join(w.home, "src", "secret-app"), "git@github.com:o/secret-app.git")
	w.hubContent(map[string]string{"claude": "c", "codex": "x"})
	w.must("", "setup", "--app", appClaude, "--app", appCodex, "--hook", "--files", "--yes")
	w.must("", "repo", "add", repo, "--yes")
	return repo
}

// toldNothing fails unless hub b got no sync, report or briefing request.
func toldNothing(t *testing.T, b *fakehub.Hub) {
	t.Helper()
	if s, r, br := b.AgentsSyncs(), b.AgentsReports(), b.AgentsBriefings(); len(s) != 0 || len(r) != 0 || len(br) != 0 {
		t.Errorf("the hub signed in to meanwhile was told about the other hub's setup: syncs %+v reports %+v briefings %+v", s, r, br)
	}
}

// #1269, item 11: `agents remove --app codex` starts while signed in to hub
// A; a second session signs out and in to hub B while it cleans up. The
// sync at its end must not send A's remaining repo paths and remotes to B.
func TestAHubSwitchDuringRemoveSendsNothingToTheNewHub(t *testing.T) {
	w := newWorld(t)
	setUpWithRepo(t, w)
	var b *fakehub.Hub
	w.afterRead = func() { b = w.signInTo() }
	w.must("", "remove", "--app", appCodex)
	if b == nil {
		t.Fatal("remove never read the sign-in")
	}
	toldNothing(t, b)
}

// The same for the session-start briefing: it must not ask hub B for a
// briefing with the folder and remotes of a repo set up for hub A, nor sync
// to it.
func TestAHubSwitchDuringABriefingSendsNothingToTheNewHub(t *testing.T) {
	w := newWorld(t)
	repo := setUpWithRepo(t, w)
	var b *fakehub.Hub
	w.afterRead = func() { b = w.signInTo() }
	if code, _, _ := w.run(`{"cwd": "`+filepath.ToSlash(repo)+`"}`, "hook", "briefing", "--app", appCodex); code != 0 {
		t.Errorf("briefing exit %d", code)
	}
	if b == nil {
		t.Fatal("the briefing never read the sign-in")
	}
	toldNothing(t, b)
}

// And for `sync`: the client and the sign-in agents.json is checked against
// come from one read, so a switch between them sends nothing to hub B.
func TestAHubSwitchDuringSyncSendsNothingToTheNewHub(t *testing.T) {
	w := newWorld(t)
	setUpWithRepo(t, w)
	var b *fakehub.Hub
	w.afterRead = func() { b = w.signInTo() }
	w.run("", "sync")
	if b == nil {
		t.Fatal("sync never read the sign-in")
	}
	toldNothing(t, b)
}

// rc24 review M7: while hub A answers a session start, a second session
// removes the setup, signs in to hub B and sets this computer up for it. The
// late answer of A must not become B's copy for offline starts.
func TestALateBriefingIsNotKeptInTheNextHubsSetup(t *testing.T) {
	w := newWorld(t)
	repo := setUpWithRepo(t, w)
	w.h.SetAgents(func(a *fakehub.Agents) { a.Briefing[appCodex] = "rules of hub A" })
	stdin := `{"cwd": "` + filepath.ToSlash(repo) + `"}`
	w.answered = func() {
		w.must("", "remove")
		w.signInTo()
		w.must("", "setup", "--app", appCodex, "--hook", "--no-files", "--yes")
	}
	w.must(stdin, "hook", "briefing", "--app", appCodex)
	l := w.local()
	if l.Hub != w.c.Base || len(l.Briefings) != 0 || len(l.FolderProjects) != 0 {
		t.Errorf("hub A's answer was kept for hub B: %+v %+v", l.Briefings, l.FolderProjects)
	}
	w.h.SetAgents(func(a *fakehub.Agents) { a.Down = true })
	if out := w.must(stdin, "hook", "briefing", "--app", appCodex); strings.Contains(out, "hub A") {
		t.Errorf("offline at hub B: %q", out)
	}
}

// The same answer is not kept either where palaia was stopped or no longer
// serves the app since.
func TestALateBriefingIsNotKeptWhereNothingWantsIt(t *testing.T) {
	for name, meanwhile := range map[string]func(w *world){
		"app removed": func(w *world) { w.must("", "remove", "--app", appCodex) },
		"stopped": func(w *world) {
			l := w.local()
			l.Stopped, l.Briefings = true, map[string]*CachedBriefing{}
			if err := l.save(); err != nil {
				w.t.Fatal(err)
			}
		},
	} {
		t.Run(name, func(t *testing.T) {
			w := newWorld(t)
			repo := setUpWithRepo(t, w)
			w.h.SetAgents(func(a *fakehub.Agents) { a.Briefing[appCodex] = "rules" })
			w.answered = func() { meanwhile(w) }
			w.must(`{"cwd": "`+filepath.ToSlash(repo)+`"}`, "hook", "briefing", "--app", appCodex)
			for key := range w.local().Briefings {
				if strings.HasPrefix(key, appCodex+"|") {
					t.Errorf("kept %q", key)
				}
			}
		})
	}
}
