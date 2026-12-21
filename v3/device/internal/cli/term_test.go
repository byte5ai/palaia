package cli

import (
	"os"
	"strings"
	"testing"
)

// A program started with its stdin on the null device (a scheduler, an AI
// app's hook) has no person to answer questions; the null device is a
// character device, so the mode alone would say otherwise.
func TestTheNullDeviceIsNoTerminal(t *testing.T) {
	f, err := os.Open(os.DevNull)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if isTerminal(f) {
		t.Error("the null device counts as a terminal")
	}
	if isTerminal(strings.NewReader("y\n")) {
		t.Error("a reader counts as a terminal")
	}
}
