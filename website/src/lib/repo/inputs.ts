/**
 * What the site is built from outside website/: the files and folders the build reads, quotes or
 * links into with a line number or a heading. A change to any of them can change a page, so the
 * dev server watches them (astro.config.ts), CI builds and tests the site when one changes
 * (.github/workflows/website.yml), and Vercel deploys again (scripts/ignore-build.sh, which
 * vercel.json runs). tests/unit/inputs.test.ts checks that the workflow and that script name every
 * one. The site's file readers (files.ts) and the link check (scripts/check-links.mjs) refuse
 * anything outside website/ and this list, so it can't fall behind what the site uses.
 */
export const REPOSITORY_INPUTS = ['skills', 'tests', 'README.md', 'CONTRIBUTING.md', 'install.py', 'LICENSE', 'brand', '.github/workflows'] as const;
