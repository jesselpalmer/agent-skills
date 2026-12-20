import { repoRoot } from './lib/repo/files.ts';
import { resolveCommit } from './lib/repo/commit.ts';

/**
 * Facts about the project that the site states in many places. Everything about the skills
 * themselves comes from the repository (see src/lib/repo), not from here.
 */
export const site = {
  name: 'Codepail',
  /** The canonical origin. Pages, the sitemap and social cards all use it. */
  url: 'https://codepail.dev',
  /** The maintainer's one-line description, used after the name in the home page title and the social card's alt text. */
  tagline: 'A toolbox of agent skills for software engineers.',
  description:
    'Codepail is an open-source toolbox of agent skills for software engineers. Plan work, review code, diagnose CI, find test coverage gaps and ship changes with Claude Code, Codex, Gemini CLI and other coding agents.',
  repo: {
    owner: 'jesselpalmer',
    name: 'codepail',
  },
  author: {
    name: 'Jesse Palmer',
    github: 'https://github.com/jesselpalmer',
    /** Waiting for the maintainer to confirm a personal site. Pages show a marked placeholder until then. */
    website: null as string | null,
  },
  license: 'MIT',
} as const;

export const repoUrl = `https://github.com/${site.repo.owner}/${site.repo.name}`;
export const cloneUrl = `${repoUrl}.git`;
export const issuesUrl = `${repoUrl}/issues`;
export const newIssueUrl = `${repoUrl}/issues/new`;

let pinned: string | undefined;

/** The full hash of the commit the site describes (see lib/repo/commit.ts). */
export function commit(): string {
  pinned ??= resolveCommit(repoRoot());
  return pinned;
}

/** The commit's short hash, as GitHub shows it. */
export function shortCommit(): string {
  return commit().slice(0, 7);
}

export function commitUrl(): string {
  return `${repoUrl}/commit/${commit()}`;
}

/** Link to a file or folder in the repository, pinned to the commit the site describes. */
export function sourceUrl(path: string, kind: 'blob' | 'tree' = 'blob'): string {
  const clean = path.replace(/^\.?\/+/, '');
  return `${repoUrl}/${kind}/${commit()}/${clean}`;
}

/** Link to lines of a file, shown as source rather than rendered, such as the start of a SKILL.md. */
export function linesUrl(path: string, from: number, to: number = from): string {
  return `${sourceUrl(path)}?plain=1#L${from}${to === from ? '' : `-L${to}`}`;
}

/**
 * The clean path a page is served at. Builds write /skills.html and /index.html, which vercel.json
 * serves as /skills and /, so canonical links and the current-page marker use those forms.
 */
export function pagePath(pathname: string): string {
  const clean = pathname.replace(/\.html$/, '').replace(/\/index$/, '/').replace(/(.)\/$/, '$1');
  return clean === '' ? '/' : clean;
}
