import path from 'node:path';

/**
 * What the site is built from outside website/: the files and folders the build reads, quotes or
 * links into with a line number or a heading. A change to any of them can change a page, so the
 * dev server watches them (astro.config.ts), CI builds and tests the site when one changes
 * (.github/workflows/website.yml), and Vercel deploys again (scripts/ignore-build.sh, which
 * vercel.json runs). tests/unit/inputs.test.ts checks that the workflow and that script cover
 * every one, and that each is written as below: from the repository's root, with no `./`, `..` or
 * trailing slash.
 *
 * isBuiltFrom below keeps this list in step with what the site uses. The readers in files.ts read
 * nothing else, and the link check (scripts/check-links.mjs) refuses a link to any other file of
 * the repository, except a link to lines at the commit the recorded runs ran on, since what a
 * commit holds never changes. So read files outside website/ through files.ts, never with
 * node:fs. An import may reach an input, as src/layouts/Base.astro imports brand/tokens.css:
 * tests/unit/inputs.test.ts fails on an import in src/ that reaches anything else, and names the
 * files in src/ that may use node:fs: files.ts, and others that use it only for files in website/.
 */
export const REPOSITORY_INPUTS = ['skills', 'tests', 'README.md', 'CONTRIBUTING.md', 'CHANGELOG.md', 'SECURITY.md', 'install.py', 'LICENSE', 'brand', '.github/workflows', '.github/ISSUE_TEMPLATE'] as const;

/** A path from the repository's root with `.`, `..`, doubled slashes and a trailing slash resolved. */
export function normalPath(relative: string): string {
  return path.posix.normalize(relative.split(path.sep).join('/')).replace(/\/$/, '');
}

/** Whether a normal path is an entry or inside it. Names are compared whole, so skills-old/ is not skills/. */
const within = (normalPath: string, entry: string) => normalPath === entry || normalPath.startsWith(`${entry}/`);

/**
 * Whether a path from the repository's root is one of the inputs above or inside one. `.`, `..`
 * and a trailing slash are resolved first, so skills/../AGENTS.md is AGENTS.md. What the site says
 * about the skills must cite an input, never the site's own text (checkCatalog).
 */
export function isInput(relative: string): boolean {
  const normal = normalPath(relative);
  return REPOSITORY_INPUTS.some((input) => within(normal, input));
}

/**
 * Whether the site is built from a path: one in website/ or in an input, read as isInput reads
 * it. The repository's root itself is neither.
 */
export function isBuiltFrom(relative: string): boolean {
  return within(normalPath(relative), 'website') || isInput(relative);
}
