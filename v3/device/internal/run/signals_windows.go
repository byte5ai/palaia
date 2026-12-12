//go:build windows

package run

import (
	"os"
	"os/exec"
	"os/signal"
)

// On Windows, Ctrl+C and Ctrl+Break go to every process attached to the
// console, the child included. palaia ignores them itself and waits for the
// child to end, so the child decides what an interrupt means.
func relaySignals(cmd *exec.Cmd) func() {
	ch := make(chan os.Signal, 1)
	signal.Notify(ch, os.Interrupt)
	done := make(chan struct{})
	go func() {
		for {
			select {
			case <-done:
				return
			case <-ch:
			}
		}
	}()
	return func() {
		signal.Stop(ch)
		close(done)
	}
}

func started(*exec.Cmd) {}

func exitCode(cmd *exec.Cmd, err error) int {
	if cmd.ProcessState == nil {
		return ExitSetupFailed
	}
	return cmd.ProcessState.ExitCode()
}
