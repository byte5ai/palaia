//go:build windows

package cli

import (
	"os"

	"golang.org/x/sys/windows"
)

// isTerminalFile reports whether f is a console a person types into.
func isTerminalFile(f *os.File) bool {
	var mode uint32
	return windows.GetConsoleMode(windows.Handle(f.Fd()), &mode) == nil
}
