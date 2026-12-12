// Package state keeps what the device program remembers between runs: which
// hub this device is signed in to, the device's identity, and where its key
// is kept. Everything lives in one folder in the user's config directory.
package state

import (
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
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

// Dir returns the folder, creating it when create is set. It is readable
// only by the user: 0700, and on Windows a protected DACL for the user
// alone (private_windows.go); a folder palaia cannot make so is refused.
func Dir(create bool) (string, error) {
	dir := os.Getenv(DirEnv)
	if dir == "" {
		base, err := os.UserConfigDir()
		if err != nil {
			return "", fmt.Errorf("cannot find your config folder: %w", err)
		}
		dir = filepath.Join(base, "palaia")
	}
	if create {
		if err := os.MkdirAll(dir, 0o700); err != nil {
			return "", fmt.Errorf("cannot create %s: %w", dir, err)
		}
		if err := secureDir(dir); err != nil {
			return "", err
		}
	}
	return dir, nil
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
	raw, err := os.ReadFile(path)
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
	dir, err := Dir(false)
	if err != nil {
		return err
	}
	var errs []error
	for _, name := range []string{"device.json", "ca.pem", "ca-key.pem", "ca.json"} {
		if err := os.Remove(filepath.Join(dir, name)); err != nil && !errors.Is(err, fs.ErrNotExist) {
			errs = append(errs, err)
		}
	}
	return errors.Join(errs...)
}

// WriteFileAtomic writes data to a temporary file in the same folder with the
// given mode and renames it into place, so a reader never sees half a file
// and a secret file (a mode without group or other bits) is never readable
// by others, not even for a moment; on Windows such a file is created with
// a DACL for the user alone.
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
