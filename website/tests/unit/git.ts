import { execFileSync } from 'node:child_process';

/**
 * The environment for git in a throwaway repository: messages in English, none of the GIT_
 * variables that a hook running the tests sets, such as GIT_DIR and GIT_INDEX_FILE, which would
 * point git at this repository instead, and none of the machine's own git config, such as signing
 * or a template. `more` is added last.
 */
export function gitEnv(more: NodeJS.ProcessEnv = {}): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = { ...process.env, LC_ALL: 'C' };
  for (const key of Object.keys(env)) if (key.startsWith('GIT_')) delete env[key];
  return { ...env, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null', ...more };
}

/** Runs git in a throwaway repository, with no hooks or signing from the machine's config, and returns what it printed, trimmed. */
export function gitIn(folder: string, ...args: string[]): string {
  return execFileSync('git', ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', '-C', folder, ...args], {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
    env: gitEnv(),
  }).trim();
}
