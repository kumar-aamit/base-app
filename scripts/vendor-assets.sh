#!/usr/bin/env bash
# Fetch htmx, fonts and icons from the npm registry into platform/baseapp/static/vendor/.
# Run on a developer machine only; the outputs are committed so image builds
# and running pods never reach the internet.
set -euo pipefail

HTMX_VERSION=2.0.11
FONT_VERSION=5.3.0
LUCIDE_VERSION=1.79.0
SIMPLE_ICONS_VERSION=16.41.0
LOGOS=(cisco splunk nvidia)
ICONS=(shield shield-check activity circle-check circle-minus triangle-alert wifi-off server monitor-smartphone zap cpu search lock coins landmark gauge sliders-horizontal info)

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENDOR="${ROOT}/platform/baseapp/static/vendor"
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT

fetch() {  # fetch <npm package> <version> <dest dir>
  local name="$1" version="$2" dest="$3" base
  base="$(basename "${name}")"
  mkdir -p "${dest}"
  curl -fsSL "https://registry.npmjs.org/${name}/-/${base}-${version}.tgz" | tar -xz -C "${dest}"
}

fetch htmx.org "${HTMX_VERSION}" "${TMP}/htmx"
fetch @fontsource/atkinson-hyperlegible-next "${FONT_VERSION}" "${TMP}/next"
fetch @fontsource/atkinson-hyperlegible-mono "${FONT_VERSION}" "${TMP}/mono"
fetch lucide-static "${LUCIDE_VERSION}" "${TMP}/lucide"
fetch simple-icons "${SIMPLE_ICONS_VERSION}" "${TMP}/simple"

mkdir -p "${VENDOR}/fonts" "${VENDOR}/icons" "${VENDOR}/logos"
cp "${TMP}/htmx/package/dist/htmx.min.js" "${VENDOR}/htmx.min.js"
for w in 400 700; do
  cp "${TMP}/next/package/files/atkinson-hyperlegible-next-latin-${w}-normal.woff2" "${VENDOR}/fonts/"
  cp "${TMP}/mono/package/files/atkinson-hyperlegible-mono-latin-${w}-normal.woff2" "${VENDOR}/fonts/"
done
for icon in "${ICONS[@]}"; do
  cp "${TMP}/lucide/package/icons/${icon}.svg" "${VENDOR}/icons/"
done
cp "${TMP}/lucide/package/LICENSE" "${VENDOR}/icons/LICENSE"
for logo in "${LOGOS[@]}"; do
  cp "${TMP}/simple/package/icons/${logo}.svg" "${VENDOR}/logos/"
done
cp "${TMP}/simple/package/LICENSE.md" "${VENDOR}/logos/LICENSE.md"

echo "Vendored htmx ${HTMX_VERSION}, Atkinson Hyperlegible ${FONT_VERSION}, lucide ${LUCIDE_VERSION}, simple-icons ${SIMPLE_ICONS_VERSION}"
