//go:build e2e

package e2e

import "testing"

// startRealHub runs the hub from this branch. It is filled in once the
// hub's credential and device packages are merged (SPEC-705 W2, W3).
func startRealHub(t *testing.T, apiAddr string, caPEM []byte) hubUnderTest {
	t.Fatal("the real hub is not wired up yet")
	return nil
}
