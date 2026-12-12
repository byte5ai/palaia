//go:build linux

package keystore

import (
	"context"
	"errors"
	"fmt"
	"os"
	"time"

	"github.com/godbus/dbus/v5"
)

// The freedesktop Secret Service (GNOME Keyring, KWallet, KeePassXC) on the
// session bus. Used only where a session bus exists and the default
// collection is unlocked; palaia never pops up an unlock prompt, it falls
// back to the 0600 file instead.
type secretService struct{}

func init() { osKeychain = secretService{} }

const (
	ssName       = "org.freedesktop.secrets"
	ssPath       = dbus.ObjectPath("/org/freedesktop/secrets")
	ssIface      = "org.freedesktop.Secret.Service"
	ssItemIface  = "org.freedesktop.Secret.Item"
	ssCollIface  = "org.freedesktop.Secret.Collection"
	ssDefaultCol = dbus.ObjectPath("/org/freedesktop/secrets/aliases/default")
)

type ssConn struct {
	*dbus.Conn
	cancel context.CancelFunc
}

func (c *ssConn) Close() {
	_ = c.Conn.Close()
	c.cancel()
}

type ssSecret struct {
	Session     dbus.ObjectPath
	Parameters  []byte
	Value       []byte
	ContentType string
}

func (secretService) describe() string { return "the Secret Service keyring of your desktop session" }

// connect opens the session bus with an overall deadline: godbus closes the
// connection when its context ends, so a stale DBUS_SESSION_BUS_ADDRESS or a
// hanging keyring cannot hang `palaia`.
func connect() (*ssConn, dbus.ObjectPath, error) {
	if os.Getenv("DBUS_SESSION_BUS_ADDRESS") == "" {
		return nil, "", errors.New("no session bus")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	bus, err := dbus.ConnectSessionBus(dbus.WithContext(ctx))
	if err != nil {
		cancel()
		return nil, "", err
	}
	conn := &ssConn{Conn: bus, cancel: cancel}
	var hasOwner bool
	if err := conn.BusObject().Call("org.freedesktop.DBus.NameHasOwner", 0, ssName).Store(&hasOwner); err != nil || !hasOwner {
		var activatable []string
		_ = conn.BusObject().Call("org.freedesktop.DBus.ListActivatableNames", 0).Store(&activatable)
		found := false
		for _, n := range activatable {
			found = found || n == ssName
		}
		if !found {
			conn.Close()
			return nil, "", errors.New("no Secret Service on the session bus")
		}
	}
	var out dbus.Variant
	var session dbus.ObjectPath
	if err := conn.Object(ssName, ssPath).Call(ssIface+".OpenSession", 0, "plain", dbus.MakeVariant("")).Store(&out, &session); err != nil {
		conn.Close()
		return nil, "", err
	}
	return conn, session, nil
}

func (s secretService) available() bool {
	conn, _, err := connect()
	if err != nil {
		return false
	}
	defer conn.Close()
	locked, err := collectionLocked(conn)
	return err == nil && !locked
}

func collectionLocked(conn *ssConn) (bool, error) {
	v, err := conn.Object(ssName, ssDefaultCol).GetProperty(ssCollIface + ".Locked")
	if err != nil {
		return true, err
	}
	locked, _ := v.Value().(bool)
	return locked, nil
}

func attrs(account string) map[string]string {
	return map[string]string{"service": service, "account": account}
}

func (secretService) set(account, secret string) error {
	conn, session, err := connect()
	if err != nil {
		return err
	}
	defer conn.Close()
	if locked, err := collectionLocked(conn); err != nil || locked {
		return errors.New("the default keyring is locked")
	}
	props := map[string]dbus.Variant{
		ssItemIface + ".Label":      dbus.MakeVariant(service),
		ssItemIface + ".Attributes": dbus.MakeVariant(attrs(account)),
	}
	sec := ssSecret{Session: session, Value: []byte(secret), ContentType: "text/plain"}
	var item, prompt dbus.ObjectPath
	if err := conn.Object(ssName, ssDefaultCol).Call(ssCollIface+".CreateItem", 0, props, sec, true).Store(&item, &prompt); err != nil {
		return err
	}
	if prompt != "/" {
		return errors.New("the keyring asked for a prompt")
	}
	return nil
}

func find(conn *ssConn, account string) ([]dbus.ObjectPath, error) {
	var unlocked, locked []dbus.ObjectPath
	if err := conn.Object(ssName, ssPath).Call(ssIface+".SearchItems", 0, attrs(account)).Store(&unlocked, &locked); err != nil {
		return nil, err
	}
	if len(unlocked) == 0 && len(locked) > 0 {
		return nil, errors.New("the keyring holding the device key is locked; unlock it and try again")
	}
	return unlocked, nil
}

func (secretService) get(account string) (string, error) {
	conn, session, err := connect()
	if err != nil {
		return "", err
	}
	defer conn.Close()
	items, err := find(conn, account)
	if err != nil {
		return "", err
	}
	if len(items) == 0 {
		return "", ErrNotFound
	}
	var sec ssSecret
	if err := conn.Object(ssName, items[0]).Call(ssItemIface+".GetSecret", 0, session).Store(&sec); err != nil {
		return "", fmt.Errorf("GetSecret: %w", err)
	}
	return string(sec.Value), nil
}

func (secretService) del(account string) error {
	conn, _, err := connect()
	if err != nil {
		return err
	}
	defer conn.Close()
	items, err := find(conn, account)
	if err != nil {
		return err
	}
	if len(items) == 0 {
		return ErrNotFound
	}
	for _, it := range items {
		var prompt dbus.ObjectPath
		if err := conn.Object(ssName, it).Call(ssItemIface+".Delete", 0).Store(&prompt); err != nil {
			return err
		}
	}
	return nil
}
