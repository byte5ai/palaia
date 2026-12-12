#!/usr/bin/env bash
# macOS only. Shows what Gatekeeper does with the unsigned, not notarized
# `palaia` binary when it arrives the way the install script fetches it:
# downloaded with curl over HTTP. Run in CI (v3-ci.yml, device-e2e on
# macOS); fails if curl marks the file as quarantined or the file does not
# run.
#
# Usage: gatekeeper-check.sh <work-dir>
set -euo pipefail

work="${1:?usage: gatekeeper-check.sh <work-dir>}"
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "${work}/srv" "${work}/dl"
case "$(uname -m)" in
  arm64) arch=arm64 ;;
  x86_64) arch=amd64 ;;
  *) echo "unknown CPU $(uname -m)" >&2; exit 1 ;;
esac

# Exactly how build-release.sh builds it.
(cd "${here}" && CGO_ENABLED=0 GOOS=darwin GOARCH="${arch}" go build -trimpath \
  -ldflags "-s -w -buildid=" -o "${work}/srv/palaia" ./cmd/palaia)

cat > "${work}/serve.go" <<'GO'
package main

import (
	"fmt"
	"net"
	"net/http"
	"os"
)

func main() {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	fmt.Println(ln.Addr().String())
	_ = http.Serve(ln, http.FileServer(http.Dir(os.Args[1])))
}
GO
(cd "${work}" && go build -o serve serve.go)
"${work}/serve" "${work}/srv" > "${work}/addr" &
server=$!
trap 'kill "${server}" 2>/dev/null || true' EXIT
for _ in $(seq 50); do [[ -s "${work}/addr" ]] && break; sleep 0.1; done
addr="$(cat "${work}/addr")"

curl -fsSL -o "${work}/dl/palaia" "http://${addr}/palaia"
chmod +x "${work}/dl/palaia"
bin="${work}/dl/palaia"

echo "== macOS $(sw_vers -productVersion), $(uname -m)"
echo "== extended attributes after the curl download:"
xattr -l "${bin}" || true
quarantined=no
if xattr -p com.apple.quarantine "${bin}" >/dev/null 2>&1; then quarantined=yes; fi
echo "quarantined: ${quarantined}"
echo "== code signature:"
codesign -dv "${bin}" 2>&1 | grep -E 'Signature|flags|Identifier' || true
echo "== Gatekeeper assessment (spctl):"
spctl --assess --type execute -vv "${bin}" 2>&1 || true
echo "== running it:"
"${bin}" version

if [[ "${quarantined}" != no ]]; then
  echo "curl marked the download as quarantined: Gatekeeper would check it on first run" >&2
  exit 1
fi
if [[ "${arch}" == arm64 ]] && ! codesign -dv "${bin}" 2>&1 | grep -q 'Signature=adhoc'; then
  echo "the arm64 binary carries no ad-hoc signature; Apple silicon refuses to run unsigned code" >&2
  exit 1
fi
echo "verdict: not quarantined, so Gatekeeper never assesses it; it runs as downloaded"
