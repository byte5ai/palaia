//go:build !windows

package run

import (
	"os"
	"os/exec"
	"os/signal"
	"sync"
	"syscall"
	"unsafe"
)

var (
	childMu sync.Mutex
	child   *os.Process
)

// relaySignals passes signals sent to palaia on to the child. SIGINT and
// SIGQUIT typed at the terminal already reach the child (it is in the same
// foreground process group), so those two are only passed on when palaia
// is not in the terminal's foreground group, i.e. when they were sent to
// palaia alone (kill, a supervisor). This avoids a doubled Ctrl+C.
func relaySignals(cmd *exec.Cmd) func() {
	ch := make(chan os.Signal, 8)
	signal.Notify(ch, syscall.SIGINT, syscall.SIGTERM, syscall.SIGHUP, syscall.SIGQUIT,
		syscall.SIGUSR1, syscall.SIGUSR2)
	done := make(chan struct{})
	go func() {
		for {
			select {
			case <-done:
				return
			case sig := <-ch:
				childMu.Lock()
				p := child
				childMu.Unlock()
				if p == nil {
					continue
				}
				if (sig == syscall.SIGINT || sig == syscall.SIGQUIT) && inForegroundGroup() {
					continue
				}
				_ = p.Signal(sig)
			}
		}
	}()
	return func() {
		signal.Stop(ch)
		close(done)
		childMu.Lock()
		child = nil
		childMu.Unlock()
	}
}

func started(cmd *exec.Cmd) {
	childMu.Lock()
	child = cmd.Process
	childMu.Unlock()
}

// inForegroundGroup reports whether palaia's process group is the
// foreground group of its controlling terminal.
func inForegroundGroup() bool {
	tty, err := os.Open("/dev/tty")
	if err != nil {
		return false
	}
	defer tty.Close()
	var pgrp int32
	_, _, errno := syscall.Syscall(syscall.SYS_IOCTL, tty.Fd(), uintptr(syscall.TIOCGPGRP), uintptr(unsafe.Pointer(&pgrp)))
	if errno != 0 {
		return false
	}
	return int(pgrp) == syscall.Getpgrp()
}

func exitCode(cmd *exec.Cmd, err error) int {
	if cmd.ProcessState == nil {
		return ExitSetupFailed
	}
	if ws, ok := cmd.ProcessState.Sys().(syscall.WaitStatus); ok && ws.Signaled() {
		return 128 + int(ws.Signal())
	}
	return cmd.ProcessState.ExitCode()
}
