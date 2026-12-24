package agents

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// Local is agents.json: what `palaia agents setup` chose on this computer
// and what palaia did there, so it can tell its own writing from the
// person's and take everything out again.
type Local struct {
	Schema int `json:"schema"`
	// Hub and Device are the sign-in this was set up for (the hub's
	// address and this device's id there). Repos, consent, approvals and
	// cached briefings belong to that sign-in only: with another one,
	// nothing here is used until `remove` and a new `setup`.
	Hub    string `json:"hub,omitempty"`
	Device string `json:"device_id,omitempty"`
	// Program is the absolute path of the palaia program the hook commands
	// name; it never changes with rule or hook updates.
	Program string `json:"program"`
	// OldPrograms are paths palaia ran from before; entries naming them are
	// still palaia's and are replaced.
	OldPrograms []string                  `json:"old_programs,omitempty"`
	Apps        map[string]*AppChoice     `json:"apps"`
	Files       map[string]*FileState     `json:"files"`      // by absolute path
	HookFiles   map[string]*HookFileState `json:"hook_files"` // by absolute path
	Repos       []Repo                    `json:"repos"`
	Approved    map[string]*HookVersion   `json:"approved_hooks"`
	Pending     map[string]*HookVersion   `json:"pending_hooks"`
	// Briefings is the last briefing per app and project ("<app>|<project
	// id>", "" = no project), printed when the hub cannot be reached.
	Briefings map[string]*CachedBriefing `json:"briefings"`
	// FolderProjects is which project the hub said a working folder belongs
	// to, by its exact path, so the cache can be used offline. Two folders
	// of one repo can belong to different projects.
	FolderProjects map[string]*FolderProject `json:"folder_projects"`
	LastSync       *time.Time                `json:"last_sync,omitempty"`
	Revision       *int64                    `json:"revision"`
	Stopped        bool                      `json:"stopped"`
}

// FileState is palaia's record of one agent file.
type FileState struct {
	Slot  string `json:"slot"`
	Level string `json:"level"` // "user" or "project"
	Repo  string `json:"repo,omitempty"`
	// Consent is the person's answer for a file palaia did not create:
	// "yes" or "no"; "" = not asked yet.
	Consent         string   `json:"consent,omitempty"`
	CreatedByPalaia bool     `json:"created_by_palaia"`
	CreatedDirs     []string `json:"created_dirs,omitempty"`
	// Separator is what palaia put before its block when it added it to a
	// file, so removing the block gives back the file byte for byte.
	Separator *string `json:"separator,omitempty"`
	// LastWritten is the SHA-256 of the block's inner content as palaia last
	// wrote it (normalised); "" = palaia has no block there.
	LastWritten string `json:"last_written_sha256,omitempty"`
	State       string `json:"state"`
	Detail      string `json:"detail,omitempty"`
	// The repo's info/exclude palaia added a line to, and exactly what.
	ExcludedInGit     string `json:"excluded_in_git,omitempty"`
	ExcludeAdded      string `json:"exclude_added,omitempty"`
	ExcludeCreated    bool   `json:"exclude_created,omitempty"`
	ExcludeDirCreated bool   `json:"exclude_dir_created,omitempty"`
}

// HookFileState is palaia's record of one app's hook config.
type HookFileState struct {
	App             string   `json:"app"`
	CreatedByPalaia bool     `json:"created_by_palaia"`
	CreatedDirs     []string `json:"created_dirs,omitempty"`
	AddedHooksKey   bool     `json:"added_hooks_key,omitempty"`
	LastWritten     string   `json:"last_written_sha256,omitempty"`
	// Paused: the person keeps their version (`resolve --keep-mine`).
	Paused bool   `json:"paused,omitempty"`
	State  string `json:"state"`
	Detail string `json:"detail,omitempty"`
}

// HookVersion is one version of one of the owner's hooks, as approved (or
// waiting) here. The approved command is the one that runs; the hub is
// never asked for it at run time.
type HookVersion struct {
	ID       string   `json:"id"`
	Name     string   `json:"name"`
	Event    string   `json:"event"`
	Matcher  string   `json:"matcher"`
	Command  string   `json:"command"`
	TimeoutS int      `json:"timeout_s"`
	Apps     []string `json:"apps"`
	Version  int      `json:"version"`
	SHA      string   `json:"sha"`
}

// fingerprint is what an approval covers: event, matcher, command,
// timeout and apps, computed here rather than taken from the hub.
func (h *HookVersion) fingerprint() string {
	s := strings.Join([]string{h.Event, h.Matcher, h.Command, strconv.Itoa(h.TimeoutS), strings.Join(sortedCopy(h.Apps), ",")}, "\x00")
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:])
}

// entrySHA binds one hook entry to exactly what was approved here for one
// app: the hook id, the app whose config holds the entry, the app's event,
// the matcher, the command and the timeout. palaia writes it onto the
// entry's command line; the runner runs the approved command only when the
// entry that invoked it carries the value of the version approved now for
// that app. An entry left from another version, another event or matcher,
// or another app's approval therefore runs nothing, wherever it was left.
func (h *HookVersion) entrySHA(app string) string {
	s := strings.Join([]string{"palaia-hook-entry-1", h.ID, app, appEvent(h.Event, app), h.Matcher, h.Command, strconv.Itoa(h.TimeoutS)}, "\x00")
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:])
}

// hookEntryArgs is what follows `agents hook ` in the entry of approved
// hook h in app's config.
func hookEntryArgs(h *HookVersion, app string) string {
	return h.ID + " --app " + app + " --sha " + h.entrySHA(app)
}

// Repo is a repo registered on this computer.
type Repo struct {
	Path    string   `json:"path"`
	Key     string   `json:"key"`
	Remotes []string `json:"remotes"`
}

// CachedBriefing is a briefing kept for offline session starts.
type CachedBriefing struct {
	Text string    `json:"text"`
	At   time.Time `json:"at"`
}

// FolderProject is the project the hub named for a working folder with the
// repo remotes it had then ("" = no project).
type FolderProject struct {
	Project string    `json:"project"`
	Remotes []string  `json:"remotes"`
	At      time.Time `json:"at"`
}

// maxFolders is how many working folders palaia remembers the project of;
// the ones seen longest ago go first.
const maxFolders = 500

// rememberFolder notes the project the hub named for folder.
func (l *Local) rememberFolder(folder, project string, remotes []string, at time.Time) {
	l.FolderProjects[filepath.Clean(folder)] = &FolderProject{Project: project, Remotes: append([]string{}, remotes...), At: at.UTC()}
	for len(l.FolderProjects) > maxFolders {
		oldest := ""
		for path, f := range l.FolderProjects {
			if oldest == "" || f.At.Before(l.FolderProjects[oldest].At) {
				oldest = path
			}
		}
		delete(l.FolderProjects, oldest)
	}
}

// folderProject is the project the hub last named for exactly this folder
// with these remotes; "" when it named none or was never asked, so a folder
// never gets the rules of a neighbour's project.
func (l *Local) folderProject(folder string, remotes []string) string {
	f := l.FolderProjects[filepath.Clean(folder)]
	if f == nil || !slices.Equal(f.Remotes, remotes) {
		return ""
	}
	return f.Project
}

const localSchema = 1

func newLocal() *Local {
	l := &Local{Schema: localSchema}
	l.init()
	return l
}

func (l *Local) init() {
	if l.Apps == nil {
		l.Apps = map[string]*AppChoice{}
	}
	if l.Files == nil {
		l.Files = map[string]*FileState{}
	}
	if l.HookFiles == nil {
		l.HookFiles = map[string]*HookFileState{}
	}
	if l.Approved == nil {
		l.Approved = map[string]*HookVersion{}
	}
	if l.Pending == nil {
		l.Pending = map[string]*HookVersion{}
	}
	if l.Briefings == nil {
		l.Briefings = map[string]*CachedBriefing{}
	}
	if l.FolderProjects == nil {
		l.FolderProjects = map[string]*FolderProject{}
	}
	if l.Repos == nil {
		l.Repos = []Repo{}
	}
}

func localPath() (string, error) {
	dir, err := state.Dir(false)
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, "agents.json"), nil
}

// loadLocal reads agents.json; nil without an error when there is none
// (`palaia agents setup` never ran here, or everything was removed).
func loadLocal() (*Local, error) {
	raw, err := state.ReadFile("agents.json")
	if errors.Is(err, fs.ErrNotExist) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var l Local
	if err := json.Unmarshal(raw, &l); err != nil {
		path, _ := localPath()
		return nil, fmt.Errorf("%s is damaged (%v); run `palaia agents setup` again", path, err)
	}
	if l.Schema > localSchema {
		return nil, fmt.Errorf("agents.json was written by a newer palaia; update this program")
	}
	l.init()
	return &l, nil
}

// save writes agents.json readable only by the user, in one step.
func (l *Local) save() error {
	if _, err := state.Dir(true); err != nil {
		return err
	}
	path, err := localPath()
	if err != nil {
		return err
	}
	raw, err := json.MarshalIndent(l, "", "  ")
	if err != nil {
		return err
	}
	return state.WriteFileAtomic(path, append(raw, '\n'), 0o600)
}

// deleteLocal removes agents.json.
func deleteLocal() error {
	path, err := localPath()
	if err != nil {
		return err
	}
	return state.Remove(path)
}

// lockLocal holds the agents lock while a command changes files.
func lockLocal() (func(), error) {
	if _, err := state.Dir(true); err != nil {
		return nil, err
	}
	return state.Lock(state.AgentsLock)
}

// programs are the paths whose hook entries are palaia's.
func (l *Local) programs(current string) []string {
	out := []string{current}
	if l.Program != "" && l.Program != current {
		out = append(out, l.Program)
	}
	for _, p := range l.OldPrograms {
		if p != current && p != l.Program {
			out = append(out, p)
		}
	}
	return out
}

func (l *Local) repo(path string) *Repo {
	for i := range l.Repos {
		if l.Repos[i].Path == path {
			return &l.Repos[i]
		}
	}
	return nil
}

func briefingKey(app, project string) string { return app + "|" + project }

// otherSignIn is why agents.json cannot be used with the sign-in hubURL /
// device; nil when it belongs to it.
func (l *Local) otherSignIn(hubURL, device string) error {
	if l.Hub != "" && l.Hub == hubURL && l.Device == device {
		return nil
	}
	again := "Run `palaia agents remove` to take out what palaia put on this computer for it, then `palaia agents setup`"
	switch {
	case l.Hub == "":
		return fmt.Errorf("palaia agents was set up on this computer without a record of the sign-in it belongs to. %s", again)
	case l.Hub != hubURL:
		return fmt.Errorf("palaia agents was set up on this computer for %s, and this device is now signed in to %s. %s", l.Hub, hubURL, again)
	default:
		return fmt.Errorf("palaia agents was set up on this computer for an earlier sign-in to %s. %s", l.Hub, again)
	}
}
