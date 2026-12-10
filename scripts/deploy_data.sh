#!/bin/sh
# Publish viewer/data as a single orphan commit on known-volume-data's main, replacing what's there.
set -e
cd "$(dirname "$0")/.."
test -f viewer/data/bands/manifest.json  # an empty export would publish an empty site
version=$(git describe --always --dirty)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp -R viewer/data/. "$tmp"
files=$(find "$tmp" -type f | wc -l | tr -d ' ')
touch "$tmp/.nojekyll"
cd "$tmp"
git init -q
git add -A
git commit -q -m "Data from known-volume $version"
git push -q --force git@github.com:schuyler/known-volume-data HEAD:main
echo "published $files files from known-volume $version"
