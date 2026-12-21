//go:build !windows

package agents

import (
	"os/exec"
)

// shellCommand runs an approved hook command the way the apps run their
// own: `sh -c`.
func shellCommand(command string) *exec.Cmd {
	sh, err := exec.LookPath("sh")
	if err != nil {
		sh = "/bin/sh"
	}
	return exec.Command(sh, "-c", command)
}
