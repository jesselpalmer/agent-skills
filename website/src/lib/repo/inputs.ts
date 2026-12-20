/**
 * What the site is built from outside website/: the files and folders the build reads, quotes or
 * links into with a line number or a heading. A change to any of them can change a page, so the
 * dev server watches them (astro.config.ts), CI builds and tests the site when one changes
 * (.github/workflows/website.yml), and Vercel deploys again (ignoreCommand in vercel.json).
 * tests/unit/inputs.test.ts checks that the workflow and vercel.json name every one.
 */
export const REPOSITORY_INPUTS = ['skills', 'tests', 'README.md', 'CONTRIBUTING.md', 'install.py', 'LICENSE', 'brand', '.github/workflows'] as const;
