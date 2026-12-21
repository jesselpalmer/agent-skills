#!/bin/sh
# Vercel's "Ignored Build Step" (vercel.json runs it from website/): exit 0 skips the build, exit
# 1 builds. It skips only when nothing the site is built from, website/ itself and every input in
# src/lib/repo/inputs.ts, has changed since this branch's last successful deployment. When it
# can't tell, it builds. Either way it says why in the build log. A change to an environment
# variable, such as a visit counter's ID, changes no file, so redeploy by hand after one.
# tests/unit/inputs.test.ts runs this script in a throwaway repository, changing each input in turn.
previous="$VERCEL_GIT_PREVIOUS_SHA"
if [ -z "$previous" ]; then
  echo "ignore-build: building, because Vercel named no earlier successful deployment of this branch to compare with (VERCEL_GIT_PREVIOUS_SHA is empty)."
  exit 1
fi
case "$previous" in
  *[!0-9a-f]*) full=no ;;
  *) if [ "${#previous}" -eq 40 ]; then full=yes; else full=no; fi ;;
esac
if [ "$full" = no ]; then
  echo "ignore-build: building, because VERCEL_GIT_PREVIOUS_SHA is $previous, not a commit's full hash."
  exit 1
fi
if ! said=$(git cat-file -e "$previous^{commit}" 2>&1); then
  echo "ignore-build: building, because git can't find $previous, the last successful deployment's commit, in this clone. git: ${said:-no message}"
  exit 1
fi
git diff --quiet "$previous" HEAD -- . ../skills ../tests ../README.md ../CONTRIBUTING.md ../CHANGELOG.md ../SECURITY.md ../install.py ../LICENSE ../brand ../.github/workflows ../.github/ISSUE_TEMPLATE
case $? in
  0)
    echo "ignore-build: skipping, because nothing the site is built from has changed since $previous."
    exit 0
    ;;
  1) echo "ignore-build: building, because the site or a file it is built from has changed since $previous." ;;
  *) echo "ignore-build: building, because git could not compare this commit with $previous." ;;
esac
exit 1
