import { execFileSync } from 'node:child_process';
import { reportProblems } from './lib/problems.ts';
import { exists, readText, repoRoot } from './lib/repo/files.ts';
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
    /** The maintainer's personal site, or null until the maintainer names one: pages then leave the link out. */
    website: 'https://jesselpalmer.com' as string | null,
  },
  /** An SPDX license id: the structured data links to opensource.org/licenses/<id>, and LICENSE must start "<id> License" (about.astro). */
  license: 'MIT',
  /**
   * The latest release tag, such as 'v1.0.0', or null before the first release. Set it when you
   * tag a release: a build in a checkout whose latest release tag differs stops until it matches
   * (releaseStatus below). Vercel's shallow clones fetch no tags, so only local and CI builds check.
   */
  release: null as string | null,
} as const;

export const repoUrl = `https://github.com/${site.repo.owner}/${site.repo.name}`;
export const cloneUrl = `${repoUrl}.git`;
/** GitHub's private vulnerability reporting form, which SECURITY.md sends reporters to. */
export const securityReportUrl = `${repoUrl}/security/advisories/new`;
/** The issue form chooser: the forms in .github/ISSUE_TEMPLATE, with blank issues turned off. */
export const issueChooserUrl = `${repoUrl}/issues/new/choose`;
/** The changelog on main, not pinned to a commit, so it always shows the newest release. */
export const changelogUrl = `${repoUrl}/blob/main/CHANGELOG.md`;

/** The issue forms in .github/ISSUE_TEMPLATE that the site links to. */
export type IssueForm = '1-bug.yml' | '2-skill-misfire.yml' | '3-agent-compatibility.yml' | '4-request.yml';

/**
 * A link that opens one issue form, with fields filled in by their ids. The build stops when the
 * form's file or a filled-in field's id is missing, so renaming either can't break a link quietly.
 */
export function issueFormUrl(template: IssueForm, fields: Record<string, string> = {}): string {
  const file = `.github/ISSUE_TEMPLATE/${template}`;
  if (!exists(repoRoot(), file)) throw new Error(`The site links to the issue form ${file}, which no longer exists.`);
  // GitHub ignores a field it doesn't know, so a renamed id would quietly stop filling it in.
  const ids = new Set([...readText(repoRoot(), file).matchAll(/^\s+id:\s*(\S+)\s*$/gm)].map((match) => match[1]));
  for (const field of Object.keys(fields)) {
    if (!ids.has(field)) throw new Error(`The site fills in "${field}" on ${file}, which has no field with that id.`);
  }
  const query = new URLSearchParams({ template, ...fields });
  return `${repoUrl}/issues/new?${query.toString()}`;
}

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
 * The release tags in a list of tags, one per line, in the order given: v1, v1.2 or v1.2.3. A
 * pre-release such as v1.2.3-rc.1 is not a release, nor is any other tag.
 */
export function releaseTags(listing: string): string[] {
  return listing.split('\n').filter((tag) => /^v\d+(?:\.\d+){0,2}$/.test(tag));
}

/** What git wrote to stderr before it failed, or '' when the error carries none. */
function gitStderr(error: unknown): string {
  return typeof error === 'object' && error !== null && 'stderr' in error ? String(error.stderr ?? '').trim() : '';
}

/**
 * Whether git failed only because there is nothing to ask it: no git installed, or a folder that
 * is not a checkout. Both happen in a build that names its commit with CODEPAIL_COMMIT
 * (lib/repo/commit.ts). Run git with LC_ALL=C, as versionTags does, so its message is in English.
 */
export function notACheckout(error: unknown): boolean {
  const code = typeof error === 'object' && error !== null && 'code' in error ? error.code : undefined;
  return code === 'ENOENT' || /not a git repository/i.test(gitStderr(error));
}

/** The checkout's release tags in version order, lowest first, or none when there is no checkout or it has no tags. */
function versionTags(): string[] {
  let out: string;
  try {
    out = execFileSync('git', ['--no-optional-locks', '-C', repoRoot(), 'tag', '--list', 'v[0-9]*', '--sort=version:refname'], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
      env: { ...process.env, LC_ALL: 'C' },
    });
  } catch (error) {
    if (notACheckout(error)) return [];
    const said = gitStderr(error);
    throw new Error(`Could not list the repository's version tags: ${said || String(error)}`, { cause: error });
  }
  return releaseTags(out);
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
