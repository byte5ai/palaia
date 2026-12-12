//go:build !darwin && !windows && !linux

package keystore

// No keychain integration on this OS: the 0600 file is used.
