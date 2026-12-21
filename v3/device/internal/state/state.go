// Package state keeps what the device program remembers between runs: which
// hub this device is signed in to, the device's identity, and where its key
// is kept. Everything lives in one folder in the user's config directory.
package state

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"time"
)

// DirEnv overrides the config folder. Meant for tests and for people who
// keep several sign-ins apart; the default is the OS's user config folder.
const DirEnv = "PALAIA_DEVICE_DIR"

// Device is what `palaia signin` records.
type Device struct {
	Hub      string `json:"hub"`
	ID       string `json:"id"`
	Name     string `json:"name"`
	Platform string `json:"platform"`
	// KeyStore names where the device key is kept: "keychain" or "file".
	KeyStore string `json:"key_store"`
}

// ErrNotSignedIn means no sign-in is recorded on this device.
var ErrNotSignedIn = errors.New("this device is not signed in to palaia")

// ownFiles are the names of palaia's own files in the folder: the sign-in
// record, the fallback device key and the device CA. Only these, and the
// folder itself, are ever restricted or read; anything else in the folder
// (the palaia program itself when it was installed there, files the user
// keeps there) is left exactly as it is.
//
// The ".next" names hold a new device CA while it is saved (SPEC-707: the
// three files are written aside first, then published with ca.json last;
// see package devca). CALock is held while the device CA is recovered,
// created or published, or removed.
//
// "agents.json" holds the choices of `palaia agents setup` on this computer
// (SPEC-710): apps and modes, consent per file, registered repos, the hook
// commands approved here and the briefing cache. The approved commands are
// what the device runs, so the file is as private as the sign-in record.
// AgentsLock is held while it is read for a change and written.
var ownFiles = []string{
	"device.json", "device-key", "ca-key.pem", "ca.pem", "ca.json",
	"ca-key.pem.next", "ca.pem.next", "ca.json.next", CALock,
	"agents.json", AgentsLock,
}

// CALock is the lock file of the device CA (issue #1046): two device
// programs started at once share the three ".next" files, so one must never
// discard or publish the other's half-written save.
const CALock = "ca.lock"

// AgentsLock is the lock file of agents.json: a sync started by hand and
// one started by an AI app's session-start hook must not write the same
// agent files at once.
const AgentsLock = "agents.lock"

// Lock waits until this process holds the lock file name (one of ownFiles)
// in the folder, which must exist, and returns how to release it. The lock
// holds across processes and across goroutines alike; a process end
// releases it.
func Lock(name string) (func(), error) {
	if !slices.Contains(ownFiles, name) {
		return nil, fmt.Errorf("%s is not one of palaia's own files", name)
	}
	dir, err := dirPath()
	if err != nil {
		return nil, err
	}
	f, err := openLock(filepath.Join(dir, name))
	if err != nil {
		return nil, fmt.Errorf("cannot open the lock %s: %w", filepath.Join(dir, name), err)
	}
	if err := lockFile(f); err != nil {
		_ = f.Close()
		return nil, fmt.Errorf("cannot lock %s: %w", filepath.Join(dir, name), err)
	}
	return func() {
		_ = unlockFile(f)
		_ = f.Close()
	}, nil
}

// TryLock is Lock without waiting: when another process or goroutine holds
// the lock, it returns ok false at once. The session-start hook uses it, so a
// sync running elsewhere never delays an AI app's session.
func TryLock(name string) (release func(), ok bool, err error) {
	if !slices.Contains(ownFiles, name) {
		return nil, false, fmt.Errorf("%s is not one of palaia's own files", name)
	}
	dir, err := dirPath()
	if err != nil {
		return nil, false, err
	}
	f, err := openLock(filepath.Join(dir, name))
	if err != nil {
		return nil, false, fmt.Errorf("cannot open the lock %s: %w", filepath.Join(dir, name), err)
	}
	got, err := tryLockFile(f)
	if err != nil || !got {
		_ = f.Close()
		if err != nil {
			return nil, false, fmt.Errorf("cannot lock %s: %w", filepath.Join(dir, name), err)
		}
		return nil, false, nil
	}
	return func() {
		_ = unlockFile(f)
		_ = f.Close()
	}, true, nil
}

// Fault is a test hook (SPEC-707): when set, it is called before each disk
// step of a save with the step's name and path, and an error it returns
// fails that step. A test makes it fail one step after another, or end the
// process there (every later step fails too), then starts again and checks
// that the state is the one before or after. Nil outside tests.
var Fault func(step, path string) error

func fault(step, path string) error {
	if Fault == nil {
		return nil
	}
	return Fault(step, path)
}

// staleTemp is how old a temporary file of an interrupted save must be
// before Dir removes it: a younger one may belong to a save that another
// palaia process is still running.
const staleTemp = 10 * time.Minute

// dirPath returns the folder's path without touching it.
func dirPath() (string, error) {
	dir := os.Getenv(DirEnv)
	if dir == "" {
		base, err := os.UserConfigDir()
		if err != nil {
			return "", fmt.Errorf("cannot find your config folder: %w", err)
		}
		dir = filepath.Join(base, "palaia")
	}
	return dir, nil
}

// Dir returns the folder, creating it when create is set. Whenever the
// folder exists, it and palaia's own files in it (ownFiles) are made readable
// only by the user before Dir returns: 0700 and 0600 without an extended
// ACL (macOS), and on Windows a protected DACL for the user alone
// (private_windows.go). A folder or file from an earlier version, or one put
// there by hand, may allow more; palaia never reads it so, and one it cannot
// restrict is refused with an error. A link (symbolic or hard) or anything
// but a plain file under one of these names is refused too, and so is a
// link or a reparse point in place of the folder (#993): palaia changes and
// reads only its own folder and files, through handles it opened and
// checked, never what a link points to. Nothing else in the folder is
// touched.
//
// All or nothing (issue #979): the folder and every one of palaia's own
// names are checked first, changing nothing, so a link or a folder under
// the fifth name leaves the folder and the first four files as they were.
// A step that fails while restricting undoes what the steps before it
// changed: the modes on Unix (a removed macOS ACL is not put back), the
// DACLs on Windows.
func Dir(create bool) (string, error) {
	dir, err := dirPath()
	if err != nil {
		return "", err
	}
	if create {
		if err := os.MkdirAll(dir, 0o700); err != nil {
			return "", fmt.Errorf("cannot create %s: %w", dir, err)
		}
	} else if _, err := os.Lstat(dir); errors.Is(err, fs.ErrNotExist) {
		return dir, nil
	}
	d, err := openFolder(dir)
	if err != nil {
		return "", err
	}
	defer d.close()
	for _, name := range ownFiles {
		if err := d.checkOwn(name); err != nil && !errors.Is(err, fs.ErrNotExist) {
			return "", err
		}
	}
	var undo undoer
	if err := d.restrict(&undo); err != nil {
		undo.run()
		return "", err
	}
	for _, name := range ownFiles {
		f, err := d.openOwn(name, &undo)
		if errors.Is(err, fs.ErrNotExist) {
			continue
		}
		if err != nil {
			undo.run()
			return "", err
		}
		_ = f.Close()
	}
	sweepTemp(dir)
	return dir, nil
}

// sweepTemp removes temporary files a save that ended midway (a crash, a
// power cut) left in the folder. Only names WriteFileAtomic gives them, and
// only old ones; a link is removed itself, never followed.
func sweepTemp(dir string) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return
	}
	for _, e := range entries {
		if !strings.HasPrefix(e.Name(), ".tmp-") || !e.Type().IsRegular() {
			continue
		}
		info, err := e.Info()
		if err != nil || time.Since(info.ModTime()) < staleTemp {
			continue
		}
		_ = Remove(filepath.Join(dir, e.Name()))
	}
}

// undoer collects how to put back what a restricting step changed.
type undoer []func()

func (u *undoer) add(f func()) { *u = append(*u, f) }

// run undoes the steps in the order they were taken: the folder first, so
// a file whose old DACL inherits from it (Windows) inherits from the
// folder's old DACL again.
func (u undoer) run() {
	for _, step := range u {
		step()
	}
}

// ReadFile reads palaia's own file name (one of ownFiles) from the folder. The
// folder and the file are made readable only by the user first (Dir,
// openOwn), and the file is read through the handle that was checked and
// restricted, so a secret in a file that allowed more is never read as it
// is, and a link put in its place is never followed; a file palaia cannot
// restrict is not read. A missing file gives an error matching
// fs.ErrNotExist.
func ReadFile(name string) ([]byte, error) {
	if !slices.Contains(ownFiles, name) {
		return nil, fmt.Errorf("%s is not one of palaia's own files", name)
	}
	dir, err := Dir(false)
	if err != nil {
		return nil, err
	}
	d, err := openFolder(dir)
	if err != nil {
		return nil, err
	}
	defer d.close()
	f, err := d.openOwn(name, &undoer{})
	if err != nil {
		return nil, err
	}
	defer f.Close()
	return io.ReadAll(f)
}

// notOwnFile explains why palaia refuses path under one of its own names.
func notOwnFile(path, what string) error {
	return fmt.Errorf("%s is %s, not a file palaia wrote; palaia does not read or change it. "+
		"Remove it, then run the command again (you may need `palaia signin` again)", path, what)
}

// cannotRestrict is the refusal for a file or folder palaia cannot make
// readable only by the user.
func cannotRestrict(path string, err error) error {
	return fmt.Errorf("cannot make %s readable only by you: %w", path, err)
}

// MkdirTemp creates a new folder for one run's files in the system's
// temporary folder, readable only by the user from the moment it exists
// (0700; on Windows a protected DACL for the user alone, inherited by what
// is created inside), whatever the temporary folder itself allows.
func MkdirTemp(prefix string) (string, error) {
	return mkdirTempPrivate(prefix)
}

func devicePath() (string, error) {
	dir, err := Dir(false)
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, "device.json"), nil
}

// Load reads the recorded sign-in.
func Load() (*Device, error) {
	path, err := devicePath()
	if err != nil {
		return nil, err
	}
	raw, err := ReadFile("device.json")
	if errors.Is(err, fs.ErrNotExist) {
		return nil, ErrNotSignedIn
	}
	if err != nil {
		return nil, err
	}
	var d Device
	if err := json.Unmarshal(raw, &d); err != nil {
		return nil, fmt.Errorf("%s is damaged (%v); run `palaia signout`, then `palaia signin`", path, err)
	}
	if d.Hub == "" {
		return nil, ErrNotSignedIn
	}
	return &d, nil
}

// Save records a sign-in.
func Save(d *Device) error {
	if _, err := Dir(true); err != nil {
		return err
	}
	path, err := devicePath()
	if err != nil {
		return err
	}
	raw, err := json.MarshalIndent(d, "", "  ")
	if err != nil {
		return err
	}
	return WriteFileAtomic(path, append(raw, '\n'), 0o600)
}

// Clear forgets the sign-in and everything derived from it (the CA).
func Clear() error {
	// Removing needs no restricting, and it removes a link itself, never
	// what it points to; so a folder Dir refuses for its modes can still be
	// cleared. The entries are removed in the folder opened itself, never
	// through a link in its place (#993).
	dir, err := dirPath()
	if err != nil {
		return err
	}
	d, err := openFolder(dir)
	if errors.Is(err, fs.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	defer d.close()
	// Not while a device program saves its CA: it would publish what is
	// removed here. Without the lock nothing is removed and the sign-out
	// says why (#1091): a concurrent save could publish the CA again.
	unlock, err := Lock(CALock)
	if err != nil {
		return err
	}
	defer unlock()
	var errs []error
	for _, name := range []string{"device.json", "ca.pem", "ca-key.pem", "ca.json", "ca-key.pem.next", "ca.pem.next", "ca.json.next"} {
		if err := d.remove(name); err != nil {
			errs = append(errs, err)
		}
	}
	return errors.Join(errs...)
}

// WriteFileAtomic writes data to a temporary file in the same folder with the
// given mode and renames it into place, so a reader never sees half a file
// and a secret file (a mode without group or other bits) is never readable
// by others, not even for a moment; on Windows such a file is created with
// a DACL for the user alone, on macOS without an extended ACL it might have
// inherited from its folder. The file is synced before the rename and the
// folder after it, so a power cut leaves the old content or the new one.
// A failed step removes the temporary file; one a process end left behind
// goes at a later Dir (sweepTemp).
func WriteFileAtomic(path string, data []byte, mode os.FileMode) error {
	if err := fault("create", path); err != nil {
		return err
	}
	var tmp *os.File
	var err error
	if mode&0o077 == 0 {
		tmp, err = createPrivate(filepath.Dir(path))
	} else {
		tmp, err = os.CreateTemp(filepath.Dir(path), ".tmp-*")
	}
	if err != nil {
		return err
	}
	name := tmp.Name()
	published := false
	defer func() {
		if !published && fault("cleanup", name) == nil {
			_ = os.Remove(name)
		}
	}()
	fail := func(err error) error {
		_ = tmp.Close()
		return err
	}
	if err := fault("chmod", name); err != nil {
		return fail(err)
	}
	if err := tmp.Chmod(mode); err != nil {
		return fail(err)
	}
	if err := fault("write", name); err != nil {
		return fail(err)
	}
	if _, err := tmp.Write(data); err != nil {
		return fail(err)
	}
	if err := fault("sync", name); err != nil {
		return fail(err)
	}
	if err := tmp.Sync(); err != nil {
		return fail(err)
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := Rename(name, path); err != nil {
		return err
	}
	published = true
	return SyncDir(filepath.Dir(path))
}

// Rename moves old to new in one step (a save's publishing step).
func Rename(old, new string) error {
	if err := fault("rename", new); err != nil {
		return err
	}
	return os.Rename(old, new)
}

// Remove removes the entry path (a link itself, never what it points to);
// a missing one is no error.
func Remove(path string) error {
	if err := fault("remove", path); err != nil {
		return err
	}
	if err := os.Remove(path); err != nil && !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	return nil
}

// SyncDir makes the folder's entries durable, so a rename or removal in it
// survives a power cut. Windows cannot open a folder for this; there the
// rename stays atomic, only its durability is weaker.
func SyncDir(dir string) error {
	if err := fault("sync-dir", dir); err != nil {
		return err
	}
	if runtime.GOOS == "windows" {
		return nil
	}
	d, err := os.Open(dir)
	if err != nil {
		return err
	}
	defer d.Close()
	return d.Sync()
}
