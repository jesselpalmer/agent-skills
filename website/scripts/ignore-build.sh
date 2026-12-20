#!/bin/sh
# Vercel's Ignored Build Step (ignoreCommand in vercel.json), run from website/. Exiting 0 skips
# the deployment and anything else builds it. It skips only when nothing the site is built from has
# changed since the branch's last successful deployment: website/ itself and the repository files
# and folders listed in src/lib/repo/inputs.ts. When it can't tell, such as on a branch's first
# deployment or when that deployment's commit is not in Vercel's shallow clone, it builds.
# tests/unit/inputs.test.ts checks the list below and runs this script in a throwaway repository.
previous="$VERCEL_GIT_PREVIOUS_SHA"
[ -n "$previous" ] && git cat-file -e "$previous^{commit}" 2>/dev/null || exit 1
git diff --quiet "$previous" HEAD -- . ../skills ../tests ../README.md ../CONTRIBUTING.md ../install.py ../LICENSE ../brand ../.github/workflows || exit 1
