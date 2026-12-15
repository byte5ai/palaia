// Package keystore keeps the device key: in the OS keychain where one is
// usable (macOS Keychain, Windows Credential Manager, the Secret Service of a
// Linux desktop session), otherwise in a file only the user can read.
package keystore

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"

	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// Env picks the store: "file" forces the file, "keychain" forces the OS
// keychain (and fails where there is none); unset means keychain when
// usable, else file.
const Env = "PALAIA_KEYSTORE"

const (
	service = "palaia device key"
	// KindKeychain and KindFile are what state.Device.KeyStore records.
	KindKeychain = "keychain"
	KindFile     = "file"
)

// ErrNotFound means no key is stored.
var ErrNotFound = errors.New("no device key stored")

// backend is one OS keychain.
type backend interface {
	set(account, secret string) error
	get(account string) (string, error)
	del(account string) error
	available() bool
	describe() string
}

// osKeychain is set by the platform file (darwin, windows, linux).
var osKeychain backend

// Store saves the key for the given hub and returns where it went.
func Store(hub, key string) (string, error) {
	mode := os.Getenv(Env)
	if mode != KindFile && osKeychain != nil && osKeychain.available() {
		if err := osKeychain.set(hub, key); err == nil {
			// A key left in the file from an earlier sign-in must not linger.
			_ = deleteFile()
			return KindKeychain, nil
		} else if mode == KindKeychain {
			return "", fmt.Errorf("cannot store the device key in %s: %w", osKeychain.describe(), err)
		}
	} else if mode == KindKeychain {
		return "", errors.New("no usable keychain on this device")
	}
	if err := writeFile(key); err != nil {
		return "", err
	}
	return KindFile, nil
}

// Load reads the key from where Store put it.
func Load(hub, kind string) (string, error) {
	if kind == KindKeychain {
		if osKeychain == nil {
			return "", ErrNotFound
		}
		key, err := osKeychain.get(hub)
		if err != nil {
			return "", fmt.Errorf("cannot read the device key from %s: %w", osKeychain.describe(), err)
		}
		return key, nil
	}
	return readFile()
}

// Delete removes the key from both places.
func Delete(hub string) error {
	var errs []error
	if osKeychain != nil && osKeychain.available() {
		if err := osKeychain.del(hub); err != nil && !errors.Is(err, ErrNotFound) {
			errs = append(errs, err)
		}
	}
	if err := deleteFile(); err != nil {
		errs = append(errs, err)
	}
	return errors.Join(errs...)
}

// DeleteFrom removes the key for hub from where Store put it (kind) and from
// the fallback file. Unlike Delete it fails when the key is in the keychain
// and the keychain cannot be used now, so a caller never reports a key as
// removed that is still there (issue #934).
func DeleteFrom(hub, kind string) error {
	if kind == KindKeychain && (osKeychain == nil || !osKeychain.available()) {
		return errors.New("the keychain that holds the device key cannot be used right now")
	}
	return Delete(hub)
}

// Describe names the place for people.
func Describe(kind string) string {
	if kind == KindKeychain && osKeychain != nil {
		return osKeychain.describe()
	}
	p, _ := FilePath()
	return "the file " + p + " (readable only by you)"
}

// FilePath is the fallback file's location.
func FilePath() (string, error) {
	dir, err := state.Dir(false)
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, "device-key"), nil
}

func writeFile(key string) error {
	if _, err := state.Dir(true); err != nil {
		return err
	}
	p, err := FilePath()
	if err != nil {
		return err
	}
	return state.WriteFileAtomic(p, []byte(key+"\n"), 0o600)
}

// readFile reads the fallback file; state.ReadFile first makes it and its
// folder readable only by the user and refuses it when it cannot.
func readFile() (string, error) {
	raw, err := state.ReadFile("device-key")
	if errors.Is(err, fs.ErrNotExist) {
		return "", ErrNotFound
	}
	if err != nil {
		return "", err
	}
	key := strings.TrimSpace(string(raw))
	if key == "" {
		return "", ErrNotFound
	}
	return key, nil
}

func deleteFile() error {
	p, err := FilePath()
	if err != nil {
		return err
	}
	if err := os.Remove(p); err != nil && !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	return nil
}
