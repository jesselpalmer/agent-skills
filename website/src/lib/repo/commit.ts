import { execFileSync } from 'node:child_process';

const SHA = /^[0-9a-f]{40}$/;

/**
 * The commit the site describes. Links to files in the repository are pinned to it, so a page and
 * the files it quotes always match, and the footer names it.
 *
 * CODEPAIL_COMMIT overrides, then Vercel's VERCEL_GIT_COMMIT_SHA, then `git rev-parse HEAD` in the
 * repository. A build from a working tree with uncommitted changes still links to HEAD.
 */
export function resolveCommit(root: string): string {
  for (const name of ['CODEPAIL_COMMIT', 'VERCEL_GIT_COMMIT_SHA']) {
    const value = process.env[name]?.trim();
    if (value === undefined || value === '') continue;
    if (!SHA.test(value)) throw new Error(`${name} should be a full 40-character commit hash, not "${value}".`);
    return value;
  }
  let head: string;
  try {
    head = execFileSync('git', ['--no-optional-locks', '-C', root, 'rev-parse', 'HEAD'], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
    }).trim();
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new Error(
      `Can't tell which commit the site describes, because \`git rev-parse HEAD\` failed in ${root}: ${reason}\n` +
        'Build from a Git checkout, or set CODEPAIL_COMMIT to the full commit hash.',
    );
  }
  if (!SHA.test(head)) throw new Error(`\`git rev-parse HEAD\` in ${root} printed "${head}", not a commit hash.`);
  return head;
}
