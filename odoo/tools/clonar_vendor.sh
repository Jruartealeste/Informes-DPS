#!/usr/bin/env bash
# Clona (o mueve) cada repo de ADHOC en vendor/ al sha fijado en versiones.lock.
# Correr parado en odoo/: bash tools/clonar_vendor.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p vendor
grep -vE '^\s*(#|$)' versiones.lock | while read -r repo sha; do
  dir="vendor/$repo"
  [ -d "$dir/.git" ] || git init -q "$dir"
  if [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null || true)" = "$sha" ]; then
    echo "= $repo ya en ${sha:0:7}"
    continue
  fi
  git -C "$dir" fetch -q --depth 1 "https://github.com/ingadhoc/$repo.git" "$sha"
  git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
  echo "+ $repo -> ${sha:0:7}"
done
