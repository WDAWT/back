#!/usr/bin/env bash
# Computes the next release from the commits added since the last tag.
# Writes its version to $1/version and its changelog to $1/notes.md.
set -euo pipefail

cliff() {
  uv run --quiet --locked --only-group release git-cliff --unreleased "$@"
}

version=$(cliff --bumped-version)
if git rev-parse --quiet --verify "refs/tags/$version" >/dev/null; then
  echo "::error::Nothing to release: $version already exists and nothing was added since."
  exit 1
fi

mkdir -p "$1"
echo "$version" >"$1/version"
cliff --tag "$version" --output "$1/notes.md"
