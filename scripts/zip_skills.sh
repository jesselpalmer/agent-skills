#!/usr/bin/env bash
# Build one ZIP per skill in dist/, for upload to Claude apps. Each ZIP holds the skill's
# folder, whose name must match the skill's name. Used by release.yml and publish_release.sh.
set -euo pipefail
shopt -s nullglob

cd "$(dirname "$0")/.."
# zip follows links, so a link in skills/ would publish whatever it points to.
links=$(find skills -type l)
if [ -n "$links" ]; then
  echo "::error::skills/ holds symbolic links, which the ZIPs would follow: $links"
  exit 1
fi
rm -rf dist
mkdir -p dist
cd skills
for dir in */; do
  s="${dir%/}"
  if [ ! -f "$s/SKILL.md" ]; then
    echo "::error::skills/$s has no SKILL.md"
    exit 1
  fi
  zip -r -X -q "../dist/$s.zip" "$s" \
    -x '*.DS_Store' '*/__pycache__/*' '*.pyc' '*/.git/*'
done
cd ..
if [ -z "$(ls dist)" ]; then
  echo "::error::No skills found to zip"
  exit 1
fi
ls -l dist
