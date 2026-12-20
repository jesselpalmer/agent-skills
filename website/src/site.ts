import { execFileSync } from 'node:child_process';
import { reportProblems } from './lib/problems.ts';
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
  /**
   * The latest version tag, such as 'v1.0.0', or null before the first release. Set it when you
   * tag a release: a build in a checkout that has a newer v* tag stops until it matches
   * (releaseStatus below). Vercel's shallow clones fetch no tags, so only local and CI builds check.
   */
  release: null as string | null,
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

/**
 * Where a page's Markdown copy is served, by the page's clean path: /index.md for the home page,
 * the path plus .md for the others. The build writes the copies (lib/agents/copies.ts).
 */
export function markdownPath(pathname: string): string {
  return pathname === '/' ? '/index.md' : `${pathname.replace(/\/$/, '')}.md`;
}

/**
 * Release tags (vMAJOR.MINOR.PATCH) in the checkout, oldest first, or none in a clone without tags.
 * Other tags that start with v and a digit, such as v2-beta, are not releases.
 */
function versionTags(): string[] {
  let out: string;
  try {
    out = execFileSync('git', ['--no-optional-locks', '-C', repoRoot(), 'tag', '--list', 'v[0-9]*', '--sort=version:refname'], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
    });
  } catch (error) {
    // Not a Git checkout (CODEPAIL_COMMIT names the commit): nothing to compare. Any other failure is a problem.
    const said = String((error as { stderr?: unknown }).stderr ?? '');
    if (/not a git repository/i.test(said)) return [];
    throw new Error(`Could not list the repository's version tags: ${said.trim() || String(error)}`);
  }
  return out.split('\n').filter((tag) => /^v\d+\.\d+\.\d+$/.test(tag));
}

/** One sentence for the footer: the latest release, or that there is none yet. */
export function releaseStatus(): string {
  const latest = versionTags().at(-1);
  if (latest !== undefined && latest !== site.release) {
    reportProblems('The website disagrees with the repository', [
      `The repository's latest version tag is ${latest}, but site.release in website/src/site.ts is ${site.release ?? 'null'}. Set it to '${latest}'.`,
    ]);
  }
  return site.release === null ? 'Pre-release. No tagged version yet, so pin a commit.' : `Latest release ${site.release}.`;
}
