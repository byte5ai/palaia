package agents

import (
	"bufio"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strings"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// Repos are found and read without the git program: the `.git` folder (or
// a `.git` file with `gitdir:` in a worktree or submodule), its `commondir`,
// and the remotes in the shared `config`.

// isRepoRoot reports whether dir has a `.git` folder or a `.git` file that
// points to one.
func isRepoRoot(dir string) bool {
	p := filepath.Join(dir, ".git")
	info, err := os.Stat(p)
	if err != nil {
		return false
	}
	if info.IsDir() {
		return true
	}
	raw, err := os.ReadFile(p)
	return err == nil && strings.HasPrefix(string(raw), "gitdir:")
}

// findRepoRoot walks up from start to the first folder that is a repo root;
// "" when start is in none.
func findRepoRoot(start string) string {
	dir, err := filepath.Abs(start)
	if err != nil {
		return ""
	}
	for {
		if isRepoRoot(dir) {
			return dir
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			return ""
		}
		dir = parent
	}
}

// gitDirs returns the repo's git folder and its common folder (the main
// repo's git folder for a worktree; the same folder otherwise).
func gitDirs(root string) (gitDir, commonDir string, err error) {
	p := filepath.Join(root, ".git")
	info, err := os.Stat(p)
	if err != nil {
		return "", "", err
	}
	gitDir = p
	if !info.IsDir() {
		raw, err := os.ReadFile(p)
		if err != nil {
			return "", "", err
		}
		line := strings.TrimSpace(strings.SplitN(string(raw), "\n", 2)[0])
		if !strings.HasPrefix(line, "gitdir:") {
			return "", "", fmt.Errorf("%s is not a git link", p)
		}
		gitDir = strings.TrimSpace(strings.TrimPrefix(line, "gitdir:"))
		if !filepath.IsAbs(gitDir) {
			gitDir = filepath.Join(root, gitDir)
		}
	}
	commonDir = gitDir
	if raw, err := os.ReadFile(filepath.Join(gitDir, "commondir")); err == nil {
		c := strings.TrimSpace(string(raw))
		if !filepath.IsAbs(c) {
			c = filepath.Join(gitDir, c)
		}
		commonDir = filepath.Clean(c)
	}
	return gitDir, commonDir, nil
}

// repoRemotes reads the remote URLs from the repo's config, normalised, in
// the order they are written, without duplicates.
func repoRemotes(root string) []string {
	remotes, err := readRemotes(root)
	if err != nil {
		return []string{}
	}
	return remotes
}

// readRemotes is repoRemotes that tells a repo without remotes from one
// that cannot be read now.
func readRemotes(root string) ([]string, error) {
	_, common, err := gitDirs(root)
	if err != nil {
		return nil, err
	}
	f, err := os.Open(filepath.Join(common, "config"))
	if err != nil {
		return nil, err
	}
	defer f.Close()
	out := []string{}
	seen := map[string]bool{}
	inRemote := false
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if strings.HasPrefix(line, "[") {
			inRemote = strings.HasPrefix(strings.ToLower(line), "[remote ")
			continue
		}
		if !inRemote {
			continue
		}
		k, v, ok := strings.Cut(line, "=")
		if !ok || !strings.EqualFold(strings.TrimSpace(k), "url") {
			continue
		}
		v = strings.Trim(strings.TrimSpace(v), `"`)
		if n := NormalizeRemote(v); n != "" && !seen[n] {
			seen[n] = true
			out = append(out, n)
		}
	}
	return out, sc.Err()
}

// NormalizeRemote turns a git remote URL into host/path: lower-case host,
// no scheme, user, port, trailing "/" or ".git"; `git@host:owner/repo`
// becomes host/owner/repo. A local path gives "".
func NormalizeRemote(raw string) string {
	raw = strings.TrimSpace(raw)
	var host, path string
	if strings.Contains(raw, "://") {
		u, err := url.Parse(raw)
		if err != nil || u.Hostname() == "" {
			return ""
		}
		host, path = u.Hostname(), u.Path
	} else {
		colon := strings.IndexByte(raw, ':')
		slash := strings.IndexByte(raw, '/')
		if colon <= 0 || (slash >= 0 && slash < colon) {
			return "" // a local path
		}
		host, path = raw[:colon], raw[colon+1:]
		if at := strings.LastIndexByte(host, '@'); at >= 0 {
			host = host[at+1:]
		}
		if len(host) == 1 {
			return "" // a Windows drive letter (C:\…)
		}
	}
	path = strings.Trim(path, "/")
	path = strings.TrimSuffix(path, ".git")
	path = strings.Trim(path, "/")
	if host == "" || path == "" {
		return ""
	}
	return strings.ToLower(host) + "/" + path
}

// repoKey is how a repo is named to the hub: the first 12 hex digits of the
// SHA-256 of its absolute path.
func repoKey(path string) string {
	sum := sha256.Sum256([]byte(path))
	return hex.EncodeToString(sum[:])[:12]
}

// excludeFile is the repo's `info/exclude` (shared by its worktrees).
func excludeFile(root string) (string, error) {
	_, common, err := gitDirs(root)
	if err != nil {
		return "", err
	}
	return filepath.Join(common, "info", "exclude"), nil
}

// addExclude adds the line "/name" to the repo's info/exclude unless a line
// already says so. It records in f what it added, so removeExclude can take
// exactly that out again.
func addExclude(root, name string, f *FileState) error {
	path, err := excludeFile(root)
	if err != nil {
		return err
	}
	line := "/" + name
	raw, err := os.ReadFile(path)
	created := false
	switch {
	case errors.Is(err, os.ErrNotExist):
		created = true
		if !exists(filepath.Dir(path)) {
			if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
				return err
			}
			f.ExcludeDirCreated = true
		}
	case err != nil:
		return err
	}
	text := string(raw)
	for _, l := range strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n") {
		if strings.TrimSpace(l) == line || strings.TrimSpace(l) == name {
			return nil // the person excludes it already; nothing of palaia's
		}
	}
	eol := lineEnding(text)
	add := line + eol
	if text != "" && !strings.HasSuffix(text, "\n") {
		add = eol + add
	}
	mode := os.FileMode(0o644)
	if info, err := os.Stat(path); err == nil {
		mode = info.Mode().Perm()
	}
	if err := state.WriteFileAtomic(path, []byte(text+add), mode); err != nil {
		return err
	}
	f.ExcludedInGit, f.ExcludeAdded, f.ExcludeCreated = path, add, created
	return nil
}

// excludeLine is the line palaia added to f's info/exclude.
func excludeLine(f *FileState) string { return strings.Trim(f.ExcludeAdded, "\r\n") }

// takeOverExclude gives f's record of its info/exclude line to another file
// in files that still needs the line: one of the same name palaia keeps in
// another worktree of the repo (they share info/exclude). It returns false
// when f was the last one, so the line can go.
func takeOverExclude(files map[string]*FileState, f *FileState) bool {
	line := excludeLine(f)
	for _, path := range sortedKeys(files) {
		o := files[path]
		if o == f || o.Repo == "" || !o.CreatedByPalaia || o.LastWritten == "" || "/"+filepath.Base(path) != line {
			continue
		}
		shared, err := excludeFile(filepath.Dir(path))
		if err != nil || resolveLink(shared) != resolveLink(f.ExcludedInGit) {
			continue
		}
		o.ExcludedInGit, o.ExcludeAdded, o.ExcludeCreated, o.ExcludeDirCreated = f.ExcludedInGit, f.ExcludeAdded, f.ExcludeCreated, f.ExcludeDirCreated
		f.ExcludedInGit, f.ExcludeAdded, f.ExcludeCreated, f.ExcludeDirCreated = "", "", false, false
		return true
	}
	return false
}

// removeExclude takes out what addExclude added: the exact text when it is
// still at the end, else the line itself. A file (and folder) palaia created
// goes when nothing else is left in it.
func removeExclude(f *FileState) error {
	if f.ExcludedInGit == "" {
		return nil
	}
	path := f.ExcludedInGit
	raw, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		f.ExcludedInGit, f.ExcludeAdded, f.ExcludeCreated, f.ExcludeDirCreated = "", "", false, false
		return nil
	}
	if err != nil {
		return err
	}
	text := string(raw)
	if strings.HasSuffix(text, f.ExcludeAdded) {
		text = text[:len(text)-len(f.ExcludeAdded)]
	} else {
		line := excludeLine(f)
		lines := strings.SplitAfter(text, "\n")
		for i, l := range lines {
			if strings.TrimRight(l, "\r\n") == line {
				lines = append(lines[:i], lines[i+1:]...)
				break
			}
		}
		text = strings.Join(lines, "")
	}
	if text == "" && f.ExcludeCreated {
		if err := state.Remove(path); err != nil {
			return err
		}
		if f.ExcludeDirCreated {
			_ = os.Remove(filepath.Dir(path)) // only when empty
		}
	} else {
		mode := os.FileMode(0o644)
		if info, err := os.Stat(path); err == nil {
			mode = info.Mode().Perm()
		}
		if err := state.WriteFileAtomic(path, []byte(text), mode); err != nil {
			return err
		}
	}
	f.ExcludedInGit, f.ExcludeAdded, f.ExcludeCreated, f.ExcludeDirCreated = "", "", false, false
	return nil
}
