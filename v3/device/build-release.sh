#!/usr/bin/env bash
# Builds the `palaia` device program for every supported OS and CPU and
# writes the checksum file the install scripts verify:
#
#   palaia_<version>_<os>_<arch>[.exe]   os ∈ linux darwin windows, arch ∈ amd64 arm64
#   palaia_<version>_checksums.txt       sha256sum format
#
# Usage: build-release.sh <version> <output-dir>
# Pure Go (CGO_ENABLED=0), -trimpath and no build id, so the same commit and
# Go version give byte-identical files on any build machine.
set -euo pipefail

version="${1:?usage: build-release.sh <version> <output-dir>}"
out="${2:?usage: build-release.sh <version> <output-dir>}"
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "${out}"
out="$(cd "${out}" && pwd)"

cd "${here}"
for os in linux darwin windows; do
  for arch in amd64 arm64; do
    name="palaia_${version}_${os}_${arch}"
    [[ "${os}" == "windows" ]] && name="${name}.exe"
    CGO_ENABLED=0 GOOS="${os}" GOARCH="${arch}" go build \
      -trimpath \
      -ldflags "-s -w -buildid= -X github.com/byte5ai/palaia/v3/device/internal/cli.Version=${version}" \
      -o "${out}/${name}" ./cmd/palaia
  done
done

cd "${out}"
sha256sum "palaia_${version}"_* | grep -v '_checksums.txt' > "palaia_${version}_checksums.txt"
cat "palaia_${version}_checksums.txt"
