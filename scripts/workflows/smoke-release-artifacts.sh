#!/usr/bin/env bash
set -euo pipefail

artifacts=$(cd "${1:?artifact directory required}" && pwd)
version=${2:?release version required}
install_dir=$(mktemp -d)
trap 'rm -rf "$install_dir"' EXIT

npm install --prefix "$install_dir" --no-audit --no-fund \
  "$artifacts/gilberto-$version.tgz" \
  "$artifacts/foomakers-gilberto-vault-bootstrap-$version.tgz"

bin="$install_dir/node_modules/.bin/gilberto"
installed_version=$("$bin" --version)
if [ "$installed_version" != "$version" ]; then
  printf 'Installed CLI version %s, expected %s\n' "$installed_version" "$version" >&2
  exit 1
fi

GILBERTO_BIN="$bin" bash apps/cli/test/smoke/bootstrap.sh base
