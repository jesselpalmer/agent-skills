#!/bin/sh
# Vercel's Ignored Build Step (ignoreCommand in vercel.json), run from website/. Exiting 0 skips
# the deployment and anything else builds it. It skips only when nothing the site is built from has
# changed since the branch's last successful deployment: website/ itself and the repository files
# and folders listed in src/lib/repo/inputs.ts. When it can't tell, such as on a branch's first
# deployment or when the last successful deployment's commit is not in Vercel's shallow clone, it
# builds. Either way it says why in the build log.
# tests/unit/inputs.test.ts runs this script in a throwaway repository, changing each input in turn.
previous="$VERCEL_GIT_PREVIOUS_SHA"
if [ -z "$previous" ]; then
  echo "ignore-build: building, because this branch has no earlier successful deployment to compare with."
  exit 1
fi
if ! git cat-file -e "$previous^{commit}" 2>/dev/null; then
  echo "ignore-build: building, because this clone doesn't have $previous, the last successful deployment's commit."
  exit 1
fi
git diff --quiet "$previous" HEAD -- . ../skills ../tests ../README.md ../CONTRIBUTING.md ../install.py ../LICENSE ../brand ../.github/workflows
case $? in
  0)
    echo "ignore-build: skipping, because nothing the site is built from has changed since $previous."
    exit 0
    ;;
  1) echo "ignore-build: building, because the site or a file it is built from has changed since $previous." ;;
  *) echo "ignore-build: building, because git could not compare this commit with $previous." ;;
esac
exit 1
