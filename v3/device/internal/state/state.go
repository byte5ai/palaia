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
	"slices"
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
var ownFiles = []string{"device.json", "device-key", "ca-key.pem", "ca.pem", "ca.json"}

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
	return dir, nil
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
	var errs []error
	for _, name := range []string{"device.json", "ca.pem", "ca-key.pem", "ca.json"} {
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
// inherited from its folder.
func WriteFileAtomic(path string, data []byte, mode os.FileMode) error {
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
	defer func() { _ = os.Remove(name) }()
	if err := tmp.Chmod(mode); err != nil {
		_ = tmp.Close()
		return err
	}
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Sync(); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	return os.Rename(name, path)
}
