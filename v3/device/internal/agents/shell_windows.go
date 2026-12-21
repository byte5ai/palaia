//go:build windows

package agents

import (
	"os"
	"os/exec"
	"syscall"
)

// shellCommand runs an approved hook command with `cmd /c`. The command line
// is passed to cmd as written: Go's argument quoting would change what cmd
// sees.
func shellCommand(command string) *exec.Cmd {
	comspec := os.Getenv("ComSpec")
	if comspec == "" {
		comspec = "cmd.exe"
	}
	c := exec.Command(comspec)
	c.SysProcAttr = &syscall.SysProcAttr{CmdLine: `"` + comspec + `" /d /s /c "` + command + `"`}
	return c
}
