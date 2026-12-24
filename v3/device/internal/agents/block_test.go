package agents

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

// fileWorld is one agent file handled by the engine directly.
type fileWorld struct {
	t    *testing.T
	e    *engine
	pf   plannedFile
	f    *FileState
	path string
}

func newFileWorld(t *testing.T) *fileWorld {
	dir := t.TempDir()
	l := newLocal()
	p := places{home: dir}
	path := filepath.Join(dir, "AGENTS.md")
	fw := &fileWorld{t: t, e: &engine{l: l, p: p, program: "/opt/palaia"}, path: path, f: &FileState{},
		pf: plannedFile{path: path, slot: slotCodex, level: "user", apps: []string{appCodex}}}
	l.Files[path] = fw.f
	return fw
}

func (fw *fileWorld) sync(content *string) { fw.e.syncFile(fw.pf, fw.f, content, false) }

func block(content string) string { return BeginLine + "\n" + content + "\n" + EndLine + "\n" }

func TestSpliceCreatesAFileForASetUpApp(t *testing.T) {
	fw := newFileWorld(t)
	fw.sync(strPtr("Use English."))
	if got := read(t, fw.path); got != block("Use English.") {
		t.Fatalf("new file:\n%q", got)
	}
	if !fw.f.CreatedByPalaia || fw.f.State != stInSync || fw.f.LastWritten != contentSHA("Use English.") {
		t.Errorf("state %+v", fw.f)
	}
}

func TestSpliceNeedsConsentForAnExistingFile(t *testing.T) {
	fw := newFileWorld(t)
	write(t, fw.path, "# My rules\n")
	fw.sync(strPtr("palaia text"))
	if got := read(t, fw.path); got != "# My rules\n" || fw.f.State != stDeclined {
		t.Fatalf("without consent: %q, state %s", got, fw.f.State)
	}
	fw.f.Consent = "no"
	fw.sync(strPtr("palaia text"))
	if got := read(t, fw.path); got != "# My rules\n" || fw.f.State != stDeclined {
		t.Fatalf("consent no: %q, state %s", got, fw.f.State)
	}
	fw.f.Consent = "yes"
	fw.sync(strPtr("palaia text"))
	if got := read(t, fw.path); got != "# My rules\n\n"+block("palaia text") {
		t.Fatalf("with consent:\n%q", got)
	}
}

func TestSpliceReplacesAnUnchangedBlockAndKeepsALocalEdit(t *testing.T) {
	fw := newFileWorld(t)
	write(t, fw.path, "before\n")
	fw.f.Consent = "yes"
	fw.sync(strPtr("one"))
	fw.sync(strPtr("two\nlines"))
	want := "before\n\n" + block("two\nlines")
	if got := read(t, fw.path); got != want {
		t.Fatalf("replace:\n%q\nwant\n%q", got, want)
	}
	// The person edits inside the block: palaia keeps it and says so.
	edited := strings.Replace(want, "two", "my own", 1) + "after\n"
	write(t, fw.path, edited)
	fw.sync(strPtr("three"))
	if got := read(t, fw.path); got != edited || fw.f.State != stChanged {
		t.Fatalf("local edit: state %s\n%q", fw.f.State, got)
	}
	// Keep mine pauses the file: nothing is written, not even later.
	fw.f.State = stPaused
	fw.sync(strPtr("four"))
	if got := read(t, fw.path); got != edited || fw.f.State != stPaused {
		t.Fatalf("paused: state %s\n%q", fw.f.State, got)
	}
	// Take palaia's: the block is palaia's again, text outside unchanged.
	fw.e.syncFile(fw.pf, fw.f, strPtr("four"), true)
	if got := read(t, fw.path); got != "before\n\n"+block("four")+"after\n" || fw.f.State != stInSync {
		t.Fatalf("take: state %s\n%q", fw.f.State, got)
	}
}

func TestSpliceDoesNotAddARemovedBlockAgain(t *testing.T) {
	fw := newFileWorld(t)
	fw.sync(strPtr("one"))
	write(t, fw.path, "I removed palaia's block\n")
	fw.sync(strPtr("two"))
	if got := read(t, fw.path); got != "I removed palaia's block\n" || fw.f.State != stRemoved {
		t.Fatalf("state %s\n%q", fw.f.State, got)
	}
	// A deleted file palaia created is not created again either.
	if err := os.Remove(fw.path); err != nil {
		t.Fatal(err)
	}
	fw.sync(strPtr("two"))
	gone(t, fw.path)
	if fw.f.State != stRemoved {
		t.Errorf("state %s", fw.f.State)
	}
}

func TestSpliceLeavesBrokenMarkersAlone(t *testing.T) {
	for name, text := range map[string]string{
		"no end":     "x\n" + BeginLine + "\nabc\n",
		"no begin":   "x\nabc\n" + EndLine + "\n",
		"two blocks": block("a") + block("b"),
		"reversed":   EndLine + "\n" + BeginLine + "\n",
	} {
		t.Run(name, func(t *testing.T) {
			fw := newFileWorld(t)
			fw.f.Consent = "yes"
			write(t, fw.path, text)
			fw.sync(strPtr("new"))
			if got := read(t, fw.path); got != text || fw.f.State != stDamaged {
				t.Errorf("state %s\n%q", fw.f.State, got)
			}
		})
	}
}

func TestSpliceNullContentRemovesPalaiasBlock(t *testing.T) {
	// In a file palaia created: the file goes.
	fw := newFileWorld(t)
	fw.sync(strPtr("one"))
	fw.sync(nil)
	gone(t, fw.path)
	if fw.f.State != stInSync || fw.f.CreatedByPalaia {
		t.Errorf("state %+v", fw.f)
	}
	// In the person's file: the file is as it was before, byte for byte.
	fw = newFileWorld(t)
	orig := "# Mine\nno final newline"
	write(t, fw.path, orig)
	fw.f.Consent = "yes"
	fw.sync(strPtr("one"))
	if got := read(t, fw.path); got != orig+"\n\n"+block("one") {
		t.Fatalf("added:\n%q", got)
	}
	fw.sync(nil)
	if got := read(t, fw.path); got != orig {
		t.Fatalf("after null:\n%q", got)
	}
	// A block changed by hand stays when palaia has nothing any more.
	fw.sync(strPtr("one"))
	write(t, fw.path, strings.Replace(read(t, fw.path), "one", "mine", 1))
	fw.sync(nil)
	if !strings.Contains(read(t, fw.path), "mine") || fw.f.State != stChanged {
		t.Errorf("changed block removed; state %s", fw.f.State)
	}
}

func TestSpliceKeepsCRLFAndFileMode(t *testing.T) {
	fw := newFileWorld(t)
	orig := "# Mine\r\nline two\r\n"
	write(t, fw.path, orig)
	if runtime.GOOS != "windows" {
		if err := os.Chmod(fw.path, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	fw.f.Consent = "yes"
	fw.sync(strPtr("a\nb"))
	want := orig + "\r\n" + BeginLine + "\r\na\r\nb\r\n" + EndLine + "\r\n"
	if got := read(t, fw.path); got != want {
		t.Fatalf("CRLF:\n%q\nwant\n%q", got, want)
	}
	fw.sync(strPtr("c"))
	if got := read(t, fw.path); got != orig+"\r\n"+BeginLine+"\r\nc\r\n"+EndLine+"\r\n" {
		t.Fatalf("CRLF replace:\n%q", got)
	}
	if fw.f.State != stInSync {
		t.Errorf("a CRLF block reads as changed: %s", fw.f.State)
	}
	if runtime.GOOS != "windows" {
		info, _ := os.Stat(fw.path)
		if info.Mode().Perm() != 0o600 {
			t.Errorf("mode %v", info.Mode())
		}
	}
	fw.sync(nil)
	if got := read(t, fw.path); got != orig {
		t.Errorf("after removal:\n%q", got)
	}
}

func TestSpliceWritesThroughALink(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("symbolic links need privileges on Windows")
	}
	fw := newFileWorld(t)
	target := filepath.Join(t.TempDir(), "dotfiles-AGENTS.md")
	write(t, target, "mine\n")
	if err := os.Symlink(target, fw.path); err != nil {
		t.Fatal(err)
	}
	fw.f.Consent = "yes"
	fw.sync(strPtr("x"))
	if info, err := os.Lstat(fw.path); err != nil || info.Mode()&os.ModeSymlink == 0 {
		t.Fatalf("the link was replaced: %v", err)
	}
	if got := read(t, target); got != "mine\n\n"+block("x") {
		t.Errorf("target:\n%q", got)
	}
}

func TestSpliceRefusesContentWithAMarker(t *testing.T) {
	fw := newFileWorld(t)
	fw.sync(strPtr("a\n<!-- palaia:end -->\nb"))
	gone(t, fw.path)
	if fw.f.State != stError {
		t.Errorf("state %s", fw.f.State)
	}
}

func TestCutKeepsTheLineBreakBeforeTextAddedAfterTheBlock(t *testing.T) {
	for _, c := range []struct{ name, before, after, want string }{
		{"text after", "A", "B\n", "A\nB\n"},
		{"text after, CRLF", "X\r\nA", "B\r\n", "X\r\nA\r\nB\r\n"},
		{"blank line after", "A", "\nB\n", "A\nB\n"},
		{"nothing after", "A", "", "A"},
		{"final line break before", "A\n", "B\n", "A\nB\n"},
		{"empty file before", "", "B\n", "B\n"},
	} {
		text, sep := appendBlock(c.before, "palaia")
		text += c.after
		if got := cutBlock(text, scanBlock(text), sep, true); got != c.want {
			t.Errorf("%s: %q, want %q", c.name, got, c.want)
		}
	}
}
