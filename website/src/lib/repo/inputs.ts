import path from 'node:path';

/**
 * What the site is built from outside website/: the files and folders the build reads, quotes or
 * links into with a line number or a heading. A change to any of them can change a page, so the
 * dev server watches them (astro.config.ts), CI builds and tests the site when one changes
 * (.github/workflows/website.yml), and Vercel deploys again (scripts/ignore-build.sh, which
 * vercel.json runs). tests/unit/inputs.test.ts checks that the workflow and that script cover
 * every one.
 *
 * isRepositoryInput below keeps the list in step with what the site uses: the readers in files.ts
 * refuse any other path, and so does the link check (scripts/check-links.mjs) for links to the
 * repository, except links to the recorded runs' commit, which never changes. So read anything
 * outside website/ through files.ts, never with node:fs directly, or nothing checks it.
 */
export const REPOSITORY_INPUTS = ['skills', 'tests', 'README.md', 'CONTRIBUTING.md', 'install.py', 'LICENSE', 'brand', '.github/workflows'] as const;

/**
 * Whether the site may read or link to a path in the repository, given relative to its root: one
 * in website/ or in an input above. `.`, `..` and a trailing slash are resolved first, so
 * skills/../AGENTS.md is AGENTS.md, and the comparison is by whole names, so skills-old/ is not
 * skills/. The repository's root itself is not an input.
 */
export function isRepositoryInput(relative: string): boolean {
  const normal = path.posix.normalize(relative.split(path.sep).join('/')).replace(/\/$/, '');
  const inside = (input: string) => normal === input || normal.startsWith(`${input}/`);
  return inside('website') || REPOSITORY_INPUTS.some(inside);
}
