package agents

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func TestNormalizeRemote(t *testing.T) {
	for in, want := range map[string]string{
		"https://github.com/byte5ai/palaia.git":         "github.com/byte5ai/palaia",
		"https://GitHub.com/byte5ai/palaia/":            "github.com/byte5ai/palaia",
		"https://user:token@github.com:443/o/r.git":     "github.com/o/r",
		"ssh://git@GitLab.Example.com:2222/grp/sub/r":   "gitlab.example.com/grp/sub/r",
		"git@github.com:byte5ai/palaia.git":             "github.com/byte5ai/palaia",
		"git@GITHUB.com:Owner/Repo":                     "github.com/Owner/Repo",
		"github.com:o/r.git/":                           "github.com/o/r",
		"/srv/git/repo.git":                             "",
		"../other":                                      "",
		`C:\repos\x`:                                    "",
		"file:///srv/git/repo.git":                      "",
		"  https://bitbucket.org/team/project.git \t\n": "bitbucket.org/team/project",
	} {
		if got := NormalizeRemote(in); got != want {
			t.Errorf("%q → %q, want %q", in, got, want)
		}
	}
}

func TestRepoAndRemotesAreFoundWithoutGit(t *testing.T) {
	dir := makeRepo(t, filepath.Join(t.TempDir(), "palaia"), "git@github.com:byte5ai/palaia.git")
	// A second remote and one repeated in another form.
	cfg := filepath.Join(dir, ".git", "config")
	write(t, cfg, read(t, cfg)+"[remote \"fork\"]\n\turl = https://github.com/me/palaia\n[remote \"dup\"]\n\turl = https://github.com/byte5ai/palaia.git\n[branch \"main\"]\n\tremote = origin\n")
	sub := filepath.Join(dir, "a", "b")
	if err := os.MkdirAll(sub, 0o755); err != nil {
		t.Fatal(err)
	}
	if got := findRepoRoot(sub); got != dir {
		t.Fatalf("root of %s = %q", sub, got)
	}
	if got := repoRemotes(dir); !reflect.DeepEqual(got, []string{"github.com/byte5ai/palaia", "github.com/me/palaia"}) {
		t.Errorf("remotes %q", got)
	}
	if got := findRepoRoot(t.TempDir()); got != "" {
		t.Errorf("outside a repo: %q", got)
	}
}

// A worktree has a `.git` file pointing into the main repo's
// .git/worktrees/<name>, whose commondir leads back to the shared folder
// with the config and info/exclude.
func makeWorktree(t *testing.T, main, wt string) {
	t.Helper()
	gd := filepath.Join(main, ".git", "worktrees", "wt")
	write(t, filepath.Join(gd, "commondir"), "../..\n")
	write(t, filepath.Join(gd, "HEAD"), "ref: refs/heads/feature\n")
	write(t, filepath.Join(wt, ".git"), "gitdir: "+gd+"\n")
}

func TestWorktreeRemotesAndExclude(t *testing.T) {
	base := t.TempDir()
	main := makeRepo(t, filepath.Join(base, "main"), "https://github.com/o/r.git")
	wt := filepath.Join(base, "wt")
	makeWorktree(t, main, wt)
	if got := findRepoRoot(filepath.Join(wt)); got != wt {
		t.Fatalf("worktree root %q", got)
	}
	if got := repoRemotes(wt); !reflect.DeepEqual(got, []string{"github.com/o/r"}) {
		t.Errorf("worktree remotes %q", got)
	}
	exclude := filepath.Join(main, ".git", "info", "exclude")
	before := read(t, exclude)
	f := &FileState{}
	if err := addExclude(wt, "AGENTS.md", f); err != nil {
		t.Fatal(err)
	}
	if f.ExcludedInGit != exclude || read(t, exclude) != before+"/AGENTS.md\n" {
		t.Fatalf("exclude %q:\n%q", f.ExcludedInGit, read(t, exclude))
	}
	if err := removeExclude(f); err != nil {
		t.Fatal(err)
	}
	if got := read(t, exclude); got != before {
		t.Errorf("after removal:\n%q", got)
	}
}

func TestExcludeKeepsThePersonsLines(t *testing.T) {
	dir := makeRepo(t, t.TempDir(), "https://github.com/o/r")
	exclude := filepath.Join(dir, ".git", "info", "exclude")
	// The person's file without a final newline, and their own entry.
	write(t, exclude, "*.log\n/CLAUDE.local.md")
	f := &FileState{}
	if err := addExclude(dir, "CLAUDE.local.md", f); err != nil {
		t.Fatal(err)
	}
	if f.ExcludedInGit != "" || read(t, exclude) != "*.log\n/CLAUDE.local.md" {
		t.Fatalf("an existing entry was added again: %q", read(t, exclude))
	}
	if err := addExclude(dir, "AGENTS.md", f); err != nil {
		t.Fatal(err)
	}
	if got := read(t, exclude); got != "*.log\n/CLAUDE.local.md\n/AGENTS.md\n" {
		t.Fatalf("added: %q", got)
	}
	// The person adds a line after palaia's: only palaia's line goes.
	write(t, exclude, read(t, exclude)+"build/\n")
	if err := removeExclude(f); err != nil {
		t.Fatal(err)
	}
	if got := read(t, exclude); got != "*.log\n/CLAUDE.local.md\nbuild/\n" {
		t.Errorf("after removal: %q", got)
	}
	// No info folder at all: palaia creates it and takes it out again.
	other := makeRepo(t, t.TempDir(), "https://github.com/o/r2")
	if err := os.RemoveAll(filepath.Join(other, ".git", "info")); err != nil {
		t.Fatal(err)
	}
	g := &FileState{}
	if err := addExclude(other, "GEMINI.md", g); err != nil {
		t.Fatal(err)
	}
	if err := removeExclude(g); err != nil {
		t.Fatal(err)
	}
	gone(t, filepath.Join(other, ".git", "info"))
}
