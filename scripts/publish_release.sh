#!/usr/bin/env bash
# Publish the newest version in CHANGELOG.md as a GitHub Release, or rehearse that. Run by
# .github/workflows/publish.yml, which sets every variable below.
#
# With DRY_RUN=true it does the same up to the point of no return: it makes the draft with every
# ZIP, checks it, then deletes it. A draft has no tag, and only people who can push see it. A dry
# run may start from any branch, so a release pull request can be rehearsed before it merges.
set -euo pipefail

: "${VERSION:?}" "${DRY_RUN:?}" "${GITHUB_REF:?}" "${GITHUB_SHA:?}" "${GITHUB_REPOSITORY:?}" "${GITHUB_SERVER_URL:?}"
case "$DRY_RUN" in
  true | false) ;;
  *)
    echo "::error::DRY_RUN is $DRY_RUN, not true or false."
    exit 1
    ;;
esac
cd "$(dirname "$0")/.."
tag="v$VERSION"

if [ "$DRY_RUN" = false ]; then
  if [ "$GITHUB_REF" != "refs/heads/main" ]; then
    echo "::error::Releases are published from main only, not $GITHUB_REF."
    exit 1
  fi
  head=$(git ls-remote origin refs/heads/main | cut -f1)
  if [ "$head" != "$GITHUB_SHA" ]; then
    echo "::error::main is at $head, not $GITHUB_SHA. Start the workflow again."
    exit 1
  fi
fi

work=$(mktemp -d)
drafted=false
finish() {
  status=$?
  trap - EXIT
  rm -rf "$work"
  # Deletes only a draft, and only once this run has started to make one.
  if [ "$drafted" = true ]; then
    if ! draft=$(gh release view "$tag" --json isDraft --jq .isDraft 2>&1); then
      echo "::error::Could not look up the draft $tag: $draft. If the releases page shows it, delete it by hand."
      status=1
    elif [ "$draft" = true ]; then
      if gh release delete "$tag" --yes; then
        echo "::notice::Deleted the draft $tag."
      else
        echo "::error::Could not delete the draft $tag. Delete it by hand before the next run."
        status=1
      fi
    else
      echo "::error::$tag is published, although GitHub reported an error. Don't run this again for it."
      status=1
    fi
  fi
  exit "$status"
}
trap finish EXIT

python3 scripts/changelog_section.py "$VERSION" >"$work/notes.md"
cat "$work/notes.md"

# Go on only when GitHub says there is no such tag or release; stop on any other error.
if out=$(gh api "repos/$GITHUB_REPOSITORY/git/ref/tags/$tag" 2>&1); then
  echo "::error::Tag $tag already exists. Add a new version to CHANGELOG.md."
  exit 1
elif ! grep -q 'HTTP 404' <<<"$out"; then
  echo "::error::Could not check for tag $tag: $out"
  exit 1
fi
if out=$(gh release view "$tag" 2>&1 >/dev/null); then
  echo "::error::A release named $tag already exists. Delete it if it is a draft, then run this again."
  exit 1
elif ! grep -qi 'not found' <<<"$out"; then
  echo "::error::Could not check for release $tag: $out"
  exit 1
fi

scripts/zip_skills.sh

# A draft creates no tag, so a failed upload leaves nothing public behind.
drafted=true
gh release create "$tag" dist/*.zip --draft --target "$GITHUB_SHA" --title "$tag" --notes-file "$work/notes.md"

expected=$(cd dist && ls | sort)
actual=$(gh release view "$tag" --json assets --jq '.assets[].name' | sort)
if [ "$expected" != "$actual" ]; then
  echo "::error::The draft's files don't match the build."
  diff <(echo "$expected") <(echo "$actual") || true
  exit 1
fi

if [ "$DRY_RUN" = true ]; then
  echo "::notice::Dry run: $tag is ready to publish from $GITHUB_SHA. Nothing was published."
  exit 0
fi

# Publishing the draft creates the tag on $GITHUB_SHA through the API.
gh release edit "$tag" --draft=false --latest
drafted=false
echo "::notice::Published $GITHUB_SERVER_URL/$GITHUB_REPOSITORY/releases/tag/$tag"

# Keeps GitHub's Latest badge, and /releases/latest, on the versioned release.
# release.yml also sets this on every run, so a failure here is fixed by its next run. $tag is
# already out, so don't turn the run red and invite a re-run that would stop at the tag check.
if out=$(gh release view skills-latest 2>&1 >/dev/null); then
  gh release edit skills-latest --prerelease --latest=false ||
    echo "::warning::$tag is published, but skills-latest could not be changed. Run release.yml by hand to mark it a pre-release."
elif ! grep -qi 'not found' <<<"$out"; then
  echo "::warning::$tag is published, but skills-latest could not be checked: $out. Run release.yml by hand to mark it a pre-release."
fi
