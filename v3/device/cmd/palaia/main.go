// Command palaia is palaia's program for devices: it signs a machine in to
// a palaia hub and runs programs that use the hub's credentials without
// ever holding them.
package main

import (
	"os"

	"github.com/byte5ai/palaia/v3/device/internal/cli"
)

func main() {
	os.Exit(cli.Main(os.Args[1:], os.Stdout, os.Stderr))
}
