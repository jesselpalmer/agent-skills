import { execFileSync, spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, test } from 'vitest';
import { parse } from 'yaml';
import { exists, readText } from '../../src/lib/repo/files.ts';
import { REPOSITORY_INPUTS } from '../../src/lib/repo/inputs.ts';

/**
 * The repository files the site is built from (src/lib/repo/inputs.ts) must each start a build:
 * otherwise a change to one passes its own pull request and stops the next one that touches the site.
 */
const repo = path.resolve('..');
const isFolder = (input: string) => statSync(path.join(repo, input)).isDirectory();
const workflow = parse(readFileSync(path.join(repo, '.github', 'workflows', 'website.yml'), 'utf8')) as { on: Record<string, { paths?: string[] } | null> };
const vercel = JSON.parse(readFileSync('vercel.json', 'utf8')) as { ignoreCommand: string };
const ignoreScript = readFileSync(path.join('scripts', 'ignore-build.sh'), 'utf8');

describe('a change to anything the site is built from', () => {
  test('names files and folders that exist', () => {
    for (const input of REPOSITORY_INPUTS) expect(() => statSync(path.join(repo, input)), input).not.toThrow();
  });

  test('runs the website workflow, on a push to main and on a pull request', () => {
    for (const event of ['push', 'pull_request']) {
      const paths = workflow.on[event]?.paths ?? [];
      expect(paths, event).toContain('website/**');
      for (const input of REPOSITORY_INPUTS) expect(paths, event).toContain(isFolder(input) ? `${input}/**` : input);
    }
  });

  test('deploys again on Vercel', () => {
    // Vercel's schema for vercel.json allows at most 256 characters here, so the command is a script.
    expect(vercel.ignoreCommand).toBe('sh scripts/ignore-build.sh');
    expect(vercel.ignoreCommand.length).toBeLessThanOrEqual(256);
    const compared = /git diff --quiet "\$previous" HEAD -- (.+?) \|\| exit 1$/m.exec(ignoreScript)?.[1]?.split(' ') ?? [];
    expect(compared).toContain('.');
    for (const input of REPOSITORY_INPUTS) expect(compared).toContain(`../${input}`);
  });
});

describe('the site reads nothing else from the repository', () => {
  test('so a file outside website/ and the inputs stops the build when the site reads it', () => {
    expect(() => readText(repo, 'AGENTS.md')).toThrow(/AGENTS\.md is outside website\/ and the inputs in src\/lib\/repo\/inputs\.ts/);
    expect(() => exists(repo, 'pyproject.toml')).toThrow(/pyproject\.toml is outside/);
    expect(() => readText(repo, 'skills/../AGENTS.md')).toThrow(/is outside/);
    expect(() => readText(repo, '.github/dependabot.yml')).toThrow(/is outside/);
  });

  test('while the inputs and website/ itself read as before', () => {
    expect(readText(repo, 'README.md')).toContain('# ');
    expect(readText(repo, 'website/package.json')).toContain('"name"');
    expect(exists(repo, 'skills/ci/SKILL.md')).toBe(true);
    expect(exists(repo, '.github/workflows/ci.yml')).toBe(true);
  });
});

describe("Vercel's skip step, scripts/ignore-build.sh", () => {
  const folder = mkdtempSync(path.join(tmpdir(), 'codepail-ignore-'));
  afterAll(() => rmSync(folder, { recursive: true, force: true }));
  const git = (...args: string[]) =>
    execFileSync('git', ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false', '-C', folder, ...args], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
      env: { ...process.env, LC_ALL: 'C' },
    }).trim();
  /** Writes a file of the throwaway repository and commits it, and returns the new commit. */
  const commit = (file: string, text: string) => {
    mkdirSync(path.dirname(path.join(folder, file)), { recursive: true });
    writeFileSync(path.join(folder, file), text);
    git('add', '-A');
    git('commit', '-q', '-m', `change ${file}`);
    return git('rev-parse', 'HEAD');
  };
  /** What the script says from website/, given the last deployment's commit: 0 skips, 1 builds. */
  const decides = (previous: string | undefined) => {
    const env: NodeJS.ProcessEnv = { ...process.env, LC_ALL: 'C' };
    delete env['VERCEL_GIT_PREVIOUS_SHA'];
    if (previous !== undefined) env['VERCEL_GIT_PREVIOUS_SHA'] = previous;
    return spawnSync('sh', ['scripts/ignore-build.sh'], { cwd: path.join(folder, 'website'), env, encoding: 'utf8' }).status;
  };

  beforeAll(() => {
    git('init', '-q');
    mkdirSync(path.join(folder, 'website', 'scripts'), { recursive: true });
    copyFileSync(path.join('scripts', 'ignore-build.sh'), path.join(folder, 'website', 'scripts', 'ignore-build.sh'));
    commit('README.md', '# Codepail\n');
  });

  test('skips when only files the site is not built from changed', () => {
    const before = git('rev-parse', 'HEAD');
    commit('AGENTS.md', '# Agents\n');
    commit('pyproject.toml', '[project]\n');
    expect(decides(before)).toBe(0);
  });

  test('builds when the site itself or a file it is built from changed', () => {
    for (const file of ['website/src/page.astro', 'skills/ci/SKILL.md', 'CONTRIBUTING.md', '.github/workflows/ci.yml']) {
      const before = git('rev-parse', 'HEAD');
      commit(file, `${file}\n`);
      expect(decides(before), file).toBe(1);
    }
  });

  test("builds when it can't tell: no earlier deployment, or a commit the clone doesn't have", () => {
    expect(decides(undefined)).toBe(1);
    expect(decides('')).toBe(1);
    expect(decides('b'.repeat(40))).toBe(1);
  });
});
