/**
 * Facts about the project that the site states in many places. Everything about the skills
 * themselves comes from the repository (see src/lib/repo), not from here.
 */
export const site = {
  name: 'Codepail',
  /** The canonical origin. Pages, the sitemap and social cards all use it. */
  url: 'https://codepail.dev',
  tagline: 'A toolbox of agent skills for software engineers.',
  description:
    'Codepail is an open-source toolbox of agent skills for software engineers. Plan work, review code, diagnose CI, find test coverage gaps and ship changes with Claude Code, Codex, Gemini CLI and other coding agents.',
  repo: {
    owner: 'jesselpalmer',
    name: 'codepail',
    branch: 'main',
  },
  author: {
    name: 'Jesse Palmer',
    github: 'https://github.com/jesselpalmer',
    website: 'https://jesselpalmer.com',
  },
  license: 'MIT',
} as const;

export const repoUrl = `https://github.com/${site.repo.owner}/${site.repo.name}`;
export const cloneUrl = `${repoUrl}.git`;
export const issuesUrl = `${repoUrl}/issues`;
export const newIssueUrl = `${repoUrl}/issues/new`;

/** Link to a file or folder in the repository on its default branch. */
export function sourceUrl(path: string, kind: 'blob' | 'tree' = 'blob'): string {
  const clean = path.replace(/^\.?\/+/, '');
  return `${repoUrl}/${kind}/${site.repo.branch}/${clean}`;
}

/**
 * The clean path a page is served at. Builds write /skills.html and /index.html, which vercel.json
 * serves as /skills and /, so canonical links and the current-page marker use those forms.
 */
export function pagePath(pathname: string): string {
  const clean = pathname.replace(/\.html$/, '').replace(/\/index$/, '/').replace(/(.)\/$/, '$1');
  return clean === '' ? '/' : clean;
}
