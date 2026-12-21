import { execFileSync, spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, test } from 'vitest';
import { parse } from 'yaml';
import { exists, isExecutable, listFiles, listFolders, readBytes, readText } from '../../src/lib/repo/files.ts';
import { isRepositoryInput, REPOSITORY_INPUTS } from '../../src/lib/repo/inputs.ts';

/**
 * The repository files the site is built from (src/lib/repo/inputs.ts) must each start a build:
 * otherwise a change to one passes its own pull request and stops the next one that touches the site.
 */
const repo = path.resolve('..');
const isFolder = (input: string) => statSync(path.join(repo, input)).isDirectory();
const workflow = parse(readFileSync(path.join(repo, '.github', 'workflows', 'website.yml'), 'utf8')) as { on: Record<string, { paths?: string[] } | null> };
const vercel = JSON.parse(readFileSync('vercel.json', 'utf8')) as { ignoreCommand: string };

/** git with its messages in English, and no hooks or signing from the machine's own config. */
const gitIn = (folder: string, ...args: string[]) =>
  execFileSync('git', ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', '-C', folder, ...args], {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, LC_ALL: 'C' },
  }).trim();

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

  test("runs Vercel's skip step from a script", () => {
    // Vercel's schema for vercel.json allows at most 256 characters here.
    expect(vercel.ignoreCommand).toBe('sh scripts/ignore-build.sh');
    expect(vercel.ignoreCommand.length).toBeLessThanOrEqual(256);
  });
});

describe('what the site may read: website/ and the inputs, nothing else', () => {
  test('is decided by the path, after .. and a trailing slash are resolved, and not by how it starts', () => {
    for (const ok of ['README.md', 'skills', 'skills/', 'skills/ci/SKILL.md', '.github/workflows/ci.yml', 'website', 'website/src/data/demos.yaml', './install.py']) {
      expect(isRepositoryInput(ok), ok).toBe(true);
    }
    for (const outside of ['AGENTS.md', 'skills/../AGENTS.md', 'skills-old/SKILL.md', 'README.md.bak', 'website-old/x', '.github/dependabot.yml', 'evals', '', '../outside', '/etc/passwd']) {
      expect(isRepositoryInput(outside), outside).toBe(false);
    }
  });

  test('so every reader stops the build on any other path', () => {
    const outside = /is outside website\/ and the inputs in src\/lib\/repo\/inputs\.ts/;
    expect(() => readText(repo, 'AGENTS.md')).toThrow(outside);
    expect(() => readBytes(repo, 'AGENTS.md')).toThrow(outside);
    expect(() => exists(repo, 'pyproject.toml')).toThrow(outside);
    expect(() => exists(repo, 'skills-old/SKILL.md')).toThrow(outside);
    expect(() => exists(repo, 'README.md.bak')).toThrow(outside);
    expect(() => listFiles(repo, 'evals')).toThrow(outside);
    expect(() => listFolders(repo, 'scripts')).toThrow(outside);
    expect(() => isExecutable(repo, 'scripts/check_commits.py')).toThrow(outside);
  });

  test('while the inputs and website/ itself read as before', () => {
    expect(readText(repo, 'README.md')).toContain('# ');
    expect(readText(repo, 'website/package.json')).toContain('"name"');
    expect(exists(repo, 'skills/ci/SKILL.md')).toBe(true);
    expect(exists(repo, '.github/workflows/ci.yml')).toBe(true);
    expect(listFolders(repo, 'skills')).toContain('ci');
  });

  test('and a link inside an input is read as the file it points to, which must be an input too', () => {
    const root = mkdtempSync(path.join(tmpdir(), 'codepail-link-'));
    try {
      mkdirSync(path.join(root, 'skills', 'x'), { recursive: true });
      writeFileSync(path.join(root, 'AGENTS.md'), '# Agents\n');
      writeFileSync(path.join(root, 'LICENSE'), 'MIT License\n');
      symlinkSync(path.join('..', '..', 'AGENTS.md'), path.join(root, 'skills', 'x', 'SKILL.md'));
      symlinkSync(path.join('..', '..', 'LICENSE'), path.join(root, 'skills', 'x', 'LICENSE'));
      expect(() => readText(root, 'skills/x/SKILL.md')).toThrow(/skills\/x\/SKILL\.md links to AGENTS\.md, which is outside website\/ and the inputs/);
      expect(readText(root, 'skills/x/LICENSE')).toBe('MIT License\n');
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });
});

describe("Vercel's skip step, scripts/ignore-build.sh", () => {
  const folder = mkdtempSync(path.join(tmpdir(), 'codepail-ignore-'));
  afterAll(() => rmSync(folder, { recursive: true, force: true }));
  const git = (...args: string[]) => gitIn(folder, ...args);
  let changes = 0;
  /** Changes a file of the throwaway repository and commits it, and returns the new commit. */
  const commit = (file: string) => {
    mkdirSync(path.dirname(path.join(folder, file)), { recursive: true });
    writeFileSync(path.join(folder, file), `change ${++changes}\n`);
    git('add', '-A');
    git('commit', '-q', '-m', `change ${file}`);
    return git('rev-parse', 'HEAD');
  };
  /** What the script decides from website/, given the last deployment's commit (0 skips, 1 builds), and why. */
  const decides = (previous: string | undefined) => {
    const env: NodeJS.ProcessEnv = { ...process.env, LC_ALL: 'C' };
    delete env['VERCEL_GIT_PREVIOUS_SHA'];
    if (previous !== undefined) env['VERCEL_GIT_PREVIOUS_SHA'] = previous;
    const result = spawnSync('sh', ['scripts/ignore-build.sh'], { cwd: path.join(folder, 'website'), env, encoding: 'utf8' });
    return { status: result.status, said: result.stdout.trim() };
  };

  beforeAll(() => {
    git('init', '-q');
    mkdirSync(path.join(folder, 'website', 'scripts'), { recursive: true });
    copyFileSync(path.join('scripts', 'ignore-build.sh'), path.join(folder, 'website', 'scripts', 'ignore-build.sh'));
    commit('README.md');
  });

  test('skips when only files the site is not built from changed, and says so', () => {
    const before = git('rev-parse', 'HEAD');
    commit('AGENTS.md');
    commit('evals/README.md');
    commit('skills-old/SKILL.md');
    expect(decides(before)).toEqual({ status: 0, said: expect.stringMatching(/^ignore-build: skipping, because nothing the site is built from has changed since [0-9a-f]{40}\.$/) });
  });

  test('builds when the site itself or any input changed', () => {
    const changed = ['website/src/page.astro', ...REPOSITORY_INPUTS.map((input) => (isFolder(input) ? `${input}/changed.txt` : input))];
    for (const file of changed) {
      const before = git('rev-parse', 'HEAD');
      commit(file);
      expect(decides(before), file).toEqual({ status: 1, said: expect.stringContaining('ignore-build: building, because the site or a file it is built from has changed') });
    }
  });

  test("builds when it can't tell: no earlier deployment, or a commit the clone doesn't have", () => {
    expect(decides(undefined)).toEqual({ status: 1, said: expect.stringContaining('no earlier successful deployment') });
    expect(decides('').status).toBe(1);
    expect(decides('b'.repeat(40))).toEqual({ status: 1, said: expect.stringContaining(`this clone doesn't have ${'b'.repeat(40)}`) });
  });
});
