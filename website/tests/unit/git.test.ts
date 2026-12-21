import { mkdtempSync, realpathSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, test, vi } from 'vitest';
import { gitEnv, gitIn } from './git.ts';

/** The tests' own git helper must never reach a repository other than the throwaway one it is given. */
describe('git for the tests', () => {
  const folders: string[] = [];
  afterEach(() => {
    vi.unstubAllEnvs();
    for (const folder of folders.splice(0)) rmSync(folder, { recursive: true, force: true });
  });
  const throwaway = () => {
    const folder = mkdtempSync(path.join(tmpdir(), 'codepail-git-'));
    folders.push(folder);
    return folder;
  };

  test('runs in the folder it is given, whatever GIT_ variables a hook left set', () => {
    const decoy = throwaway();
    gitIn(decoy, 'init', '-q');
    // As a pre-commit hook that runs the tests leaves them, pointing at another repository.
    vi.stubEnv('GIT_DIR', path.join(decoy, '.git'));
    vi.stubEnv('GIT_INDEX_FILE', path.join(decoy, '.git', 'index'));
    const folder = throwaway();
    gitIn(folder, 'init', '-q');
    expect(gitIn(folder, 'rev-parse', '--absolute-git-dir')).toBe(path.join(realpathSync(folder), '.git'));
  });

  test("reads none of the machine's git config, and adds what it is given last", () => {
    vi.stubEnv('GIT_DIR', '/elsewhere');
    const env = gitEnv({ GIT_CONFIG_GLOBAL: '/tmp/given', EXTRA: '1' });
    expect(Object.keys(env).filter((key) => key.startsWith('GIT_')).sort()).toEqual(['GIT_CONFIG_GLOBAL', 'GIT_CONFIG_NOSYSTEM']);
    expect([env['GIT_CONFIG_NOSYSTEM'], env['GIT_CONFIG_GLOBAL'], env['EXTRA'], env['LC_ALL']]).toEqual(['1', '/tmp/given', '1', 'C']);
  });
});
