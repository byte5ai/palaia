//go:build windows

package run

import (
	"encoding/pem"
	"fmt"
	"syscall"
	"unsafe"
)

// The certificates of the current user's and the machine's "ROOT" stores
// (the user view includes the machine's), exported as PEM.
func platformRoots() ([]byte, error) {
	name, _ := syscall.UTF16PtrFromString("ROOT")
	store, err := syscall.CertOpenSystemStore(0, name)
	if err != nil {
		return nil, fmt.Errorf("cannot open the Windows certificate store: %w", err)
	}
	defer syscall.CertCloseStore(store, 0)
	var out []byte
	var ctx *syscall.CertContext
	for {
		ctx, err = syscall.CertEnumCertificatesInStore(store, ctx)
		if err != nil || ctx == nil {
			break
		}
		der := unsafe.Slice(ctx.EncodedCert, ctx.Length)
		out = append(out, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: append([]byte(nil), der...)})...)
	}
	return out, nil
}
