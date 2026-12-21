import { spawnSync } from 'node:child_process';
import { chmodSync, copyFileSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, test } from 'vitest';
import { parse } from 'yaml';
import { exists, isExecutable, isFile, listFiles, listFolders, readBytes, readText, realPath, refusal } from '../../src/lib/repo/files.ts';
import { isBuiltFrom, isInput, REPOSITORY_INPUTS } from '../../src/lib/repo/inputs.ts';
import { gitEnv, gitIn } from './git.ts';

/**
 * The repository files the site is built from (src/lib/repo/inputs.ts) must each start a build:
 * otherwise a change to one passes its own pull request and stops the next one that touches the
 * site. And the site may read and link to nothing else (isBuiltFrom), so the list can't fall
 * behind what it uses.
 */
const repo = path.resolve('..');
const isFolder = (input: string) => statSync(path.join(repo, input)).isDirectory();
const workflow = parse(readFileSync(path.join(repo, '.github', 'workflows', 'website.yml'), 'utf8')) as { on: Record<string, { paths?: string[] } | null> };
const vercel = JSON.parse(readFileSync('vercel.json', 'utf8')) as { ignoreCommand: string };

/** A throwaway folder for one test, removed after it. */
function inTemporaryFolder(prefix: string, use: (folder: string) => void): void {
  const folder = mkdtempSync(path.join(tmpdir(), prefix));
  try {
    use(folder);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}

describe('a change to anything the site is built from', () => {
  test('names files and folders that exist', () => {
    for (const input of REPOSITORY_INPUTS) expect(() => statSync(path.join(repo, input)), input).not.toThrow();
  });

  test('names each one once, from the root, in the form isInput compares: no ./, .. or trailing slash', () => {
    expect(new Set(REPOSITORY_INPUTS).size).toBe(REPOSITORY_INPUTS.length);
    for (const input of REPOSITORY_INPUTS) {
      expect(path.posix.normalize(input), input).toBe(input);
      expect(input, input).not.toMatch(/^\.\.?(?:\/|$)|^\/|\/$/);
      expect(isInput(input), input).toBe(true);
    }
  });

  test('runs the website workflow, on a push to main and on a pull request', () => {
    for (const event of ['push', 'pull_request']) {
      const paths = workflow.on[event]?.paths ?? [];
      expect(paths, event).toContain('website/**');
      for (const input of REPOSITORY_INPUTS) expect(paths, event).toContain(isFolder(input) ? `${input}/**` : input);
    }
  });

  test("is checked by Vercel's skip step, which vercel.json runs as a script", () => {
    // Vercel's schema for vercel.json allows at most 256 characters here. Which inputs the script
    // covers is tested below, by changing each one.
    expect(vercel.ignoreCommand).toBe('sh scripts/ignore-build.sh');
    expect(vercel.ignoreCommand.length).toBeLessThanOrEqual(256);
  });
});

describe('what the site may read: website/ and the inputs, nothing else', () => {
  test('is decided by the path, after .. and a trailing slash are resolved, and not by how it starts', () => {
    for (const input of ['README.md', 'skills', 'skills/', 'skills/ci/SKILL.md', '.github/workflows/ci.yml', './install.py']) {
      expect([isInput(input), isBuiltFrom(input)], input).toEqual([true, true]);
    }
    // The site's own files are built from, but they are not inputs: the site can't cite itself.
    for (const own of ['website', 'website/', 'website/src/data/demos.yaml', 'skills/../website/README.md']) {
      expect([isInput(own), isBuiltFrom(own)], own).toEqual([false, true]);
    }
    for (const outside of ['AGENTS.md', 'skills/../AGENTS.md', 'skills-old/SKILL.md', 'README.md.bak', 'website-old/x', '.github/dependabot.yml', 'evals', '', '.', '../outside', '/etc/passwd']) {
      expect([isInput(outside), isBuiltFrom(outside)], outside).toEqual([false, false]);
    }
  });

  test('so every reader stops the build on any other path, and refusal says why without throwing', () => {
    const outside = /is outside website\/ and the inputs in src\/lib\/repo\/inputs\.ts/;
    expect(() => readText(repo, 'AGENTS.md')).toThrow(outside);
    expect(() => readBytes(repo, 'AGENTS.md')).toThrow(outside);
    expect(() => exists(repo, 'pyproject.toml')).toThrow(outside);
    expect(() => exists(repo, 'skills-old/SKILL.md')).toThrow(outside);
    expect(() => exists(repo, 'README.md.bak')).toThrow(outside);
    expect(() => isFile(repo, 'AGENTS.md')).toThrow(outside);
    expect(() => listFiles(repo, 'evals')).toThrow(outside);
    expect(() => listFolders(repo, 'scripts')).toThrow(outside);
    expect(() => isExecutable(repo, 'scripts/check_commits.py')).toThrow(outside);
    expect(refusal(repo, 'AGENTS.md')).toMatch(outside);
    // A missing file is not refused: whether it exists is the caller's question.
    expect([refusal(repo, 'README.md'), refusal(repo, 'skills/missing/SKILL.md'), refusal(repo, 'README.md/x')]).toEqual([null, null, null]);
  });

  test('while the inputs and website/ itself read as before', () => {
    expect(readText(repo, 'README.md')).toContain('# ');
    expect(readText(repo, 'website/package.json')).toContain('"name"');
    expect(exists(repo, 'skills/ci/SKILL.md')).toBe(true);
    expect(exists(repo, '.github/workflows/ci.yml')).toBe(true);
    expect(listFolders(repo, 'skills')).toContain('ci');
    expect([isFile(repo, 'README.md'), isFile(repo, 'skills'), isFile(repo, 'skills/missing.md'), isFile(repo, 'README.md/x')]).toEqual([true, false, false, false]);
  });

  test('and a link is read as what it points to, which must be in website/ or an input too', () => {
    inTemporaryFolder('codepail-outside-', (elsewhere) => {
      writeFileSync(path.join(elsewhere, 'notes.md'), '# Notes\n');
      inTemporaryFolder('codepail-link-', (root) => {
        for (const folder of ['skills/x', 'skills/z', 'skills/w', 'evals']) mkdirSync(path.join(root, folder), { recursive: true });
        writeFileSync(path.join(root, 'AGENTS.md'), '# Agents\n');
        writeFileSync(path.join(root, 'LICENSE'), 'MIT License\n');
        writeFileSync(path.join(root, 'evals', 'README.md'), '# Evals\n');
        symlinkSync(path.join('..', '..', 'AGENTS.md'), path.join(root, 'skills', 'x', 'SKILL.md'));
        symlinkSync(path.join('..', '..', 'LICENSE'), path.join(root, 'skills', 'x', 'LICENSE'));
        symlinkSync(path.join('..', 'evals'), path.join(root, 'skills', 'y'));
        symlinkSync(path.join(elsewhere, 'notes.md'), path.join(root, 'skills', 'z', 'SKILL.md'));
        symlinkSync('missing.md', path.join(root, 'skills', 'w', 'SKILL.md'));

        expect(() => readText(root, 'skills/x/SKILL.md')).toThrow(/^skills\/x\/SKILL\.md is read through a symbolic link as AGENTS\.md, which is outside website\/ and the inputs/);
        expect(readText(root, 'skills/x/LICENSE')).toBe('MIT License\n');
        // A link to a file is listed as that file; reading it is checked like any other path.
        expect(listFiles(root, 'skills/x')).toEqual(['LICENSE', 'SKILL.md']);
        // Through a linked folder.
        expect(() => exists(root, 'skills/y/README.md')).toThrow(/^skills\/y\/README\.md is read through a symbolic link as evals\/README\.md, which is outside/);
        expect(() => listFolders(root, 'skills')).toThrow(/^skills\/y links to a folder\. Copy its files in instead\.$/);
        // Out of the repository altogether.
        expect(() => readText(root, 'skills/z/SKILL.md')).toThrow(/^skills\/z\/SKILL\.md is read through a symbolic link as \.\.\/.*notes\.md, which is outside/);
        // To nothing.
        expect(() => exists(root, 'skills/w/SKILL.md')).toThrow(/^skills\/w\/SKILL\.md is a symbolic link to missing\.md, which does not exist\.$/);
        expect(() => listFiles(root, 'skills/w')).toThrow(/^skills\/w\/SKILL\.md is a symbolic link to missing\.md, which does not exist\.$/);
      });
    });
  });

  test('and a missing path is refused too when a link on the way leads outside, or nowhere', () => {
    inTemporaryFolder('codepail-ways-', (root) => {
      for (const folder of ['skills', 'evals']) mkdirSync(path.join(root, folder));
      symlinkSync(path.join('..', 'evals'), path.join(root, 'skills', 'out'));
      symlinkSync('gone', path.join(root, 'skills', 'nowhere'));
      symlinkSync('nowhere', path.join(root, 'skills', 'chain'));
      symlinkSync('loop', path.join(root, 'skills', 'loop'));
      symlinkSync('loop', path.join(root, 'skills', 'into-loop'));
      // A file added there later would be outside what starts a build.
      expect(refusal(root, 'skills/out/new.md')).toMatch(/^skills\/out\/new\.md is read through a symbolic link as evals\/new\.md, which is outside/);
      expect(refusal(root, 'skills/nowhere/SKILL.md')).toBe('skills/nowhere/SKILL.md is in skills/nowhere, a symbolic link to gone, which does not exist.');
      expect(refusal(root, 'skills/chain/SKILL.md')).toBe('skills/chain/SKILL.md is in skills/chain, a symbolic link to nowhere, which leads nowhere.');
      expect(refusal(root, 'skills/loop')).toBe('skills/loop is a symbolic link to loop, which ends in a loop of symbolic links.');
      // And a link whose loop is further on.
      expect(refusal(root, 'skills/into-loop')).toBe('skills/into-loop is a symbolic link to loop, which ends in a loop of symbolic links.');
      // A listing names the first such link by name, the same on every machine.
      expect(() => listFolders(root, 'skills')).toThrow(/^skills\/chain is a symbolic link to nowhere, which leads nowhere\.$/);
      // Refused before the disk is asked, which would throw a less useful error.
      expect(refusal(root, 'skills/x\0.md')).toBe('"skills/x\\u0000.md" has a NUL character, which no path can have.');
    });
  });

  test('and realPath names the file a path reads once links are followed', () => {
    inTemporaryFolder('codepail-real-', (root) => {
      mkdirSync(path.join(root, 'skills', 'x'), { recursive: true });
      writeFileSync(path.join(root, 'LICENSE'), 'MIT License\n');
      writeFileSync(path.join(root, 'skills', 'x', 'SKILL.md'), '# x\n');
      symlinkSync(path.join('..', '..', 'LICENSE'), path.join(root, 'skills', 'x', 'LICENSE'));
      const paths = ['skills/x/LICENSE', 'skills/x/SKILL.md', 'skills/x/../x/SKILL.md', 'skills/x/missing.md'];
      expect(paths.map((p) => realPath(root, p))).toEqual(['LICENSE', 'skills/x/SKILL.md', 'skills/x/SKILL.md', 'skills/x/missing.md']);
      expect(() => realPath(root, 'AGENTS.md')).toThrow(/^AGENTS\.md is outside website\//);
    });
  });

  test('and a folder list leaves out what a checkout, an editor or a run leaves behind', () => {
    inTemporaryFolder('codepail-leftovers-', (root) => {
      for (const folder of ['ci', '__pycache__', '.cache']) mkdirSync(path.join(root, 'skills', folder), { recursive: true });
      symlinkSync('gone', path.join(root, 'skills', '.old'));
      expect(listFolders(root, 'skills')).toEqual(['ci']);
    });
  });

  test('and an executable bit is read as the checkout has it, from the file a link points to', () => {
    inTemporaryFolder('codepail-modes-', (root) => {
      const scripts = path.join(root, 'skills', 'x', 'scripts');
      mkdirSync(scripts, { recursive: true });
      const modes: [string, number][] = [
        ['plain.sh', 0o644],
        ['everyone.sh', 0o755],
        ['owner.sh', 0o744],
      ];
      for (const [name, mode] of modes) {
        writeFileSync(path.join(scripts, name), '#!/bin/sh\n');
        chmodSync(path.join(scripts, name), mode);
      }
      // The link's own mode has the executable bits set (a link is rwxrwxrwx on Linux); the file
      // it points to has none of them.
      symlinkSync('plain.sh', path.join(scripts, 'linked.sh'));
      const names = ['plain.sh', 'everyone.sh', 'owner.sh', 'linked.sh'];
      expect(names.map((name) => isExecutable(root, `skills/x/scripts/${name}`))).toEqual([false, true, true, false]);
    });
  });
});

describe('the code in src/', () => {
  const sources: string[] = (readdirSync('src', { recursive: true, encoding: 'utf8' }) as string[])
    .filter((file) => /\.(?:ts|mts|mjs|js|astro|css)$/.test(file))
    .map((file) => path.join('src', file).split(path.sep).join('/'))
    .sort();
  const read = (file: string) => readFileSync(file, 'utf8');

  test('imports nothing outside website/ and the inputs, read as files.ts reads them', () => {
    // The ways files in src/ pull in another today: import … from '…', export … from '…',
    // import '…', import('…'), import.meta.glob('…') or import.meta.glob(['…', …]),
    // new URL('…', import.meta.url), and in styles @import '…' and url(…), quoted or not. A
    // package's name doesn't start with . or /, and is in website/. A path that starts with one /
    // is from website/, as Vite reads it.
    const quoted = [/(?:\bfrom\s*|\bimport\s*\(?\s*|@import\s+(?:url\(\s*)?)(['"`])([^'"`]+)\1/g, /\bnew\s+URL\(\s*(['"`])([^'"`]+)\1\s*,\s*import\.meta\.url\s*\)/g];
    const styleUrl = /\burl\(\s*(['"]?)([^'"()\s]+)\1\s*\)/g;
    const globs = /\bimport\.meta\.glob\(\s*(\[[^\]]*\]|(['"`])[^'"`]*\2)/g;
    const specifiersIn = (file: string): string[] => {
      const text = read(file);
      const patterns = /\.(?:css|astro)$/.test(file) ? [...quoted, styleUrl] : quoted;
      return [
        ...patterns.flatMap((pattern) => [...text.matchAll(pattern)].map((match) => match[2] ?? '')),
        ...[...text.matchAll(globs)].flatMap(([, list = '']) => [...list.matchAll(/(['"`])([^'"`]+)\1/g)].map((match) => (match[2] ?? '').replace(/^!/, ''))),
      ];
    };
    const refused: string[] = [];
    const outsideWebsite: string[] = [];
    let relative = 0;
    for (const file of sources) {
      for (const specifier of specifiersIn(file)) {
        if (!/^(?:\.|\/(?!\/))/.test(specifier)) continue;
        relative += 1;
        const bare = specifier.replace(/[?#].*$/, '');
        const full = bare.startsWith('/') ? path.resolve(bare.slice(1)) : path.resolve(path.dirname(file), bare);
        const target = path.relative(repo, full).split(path.sep).join('/');
        const why = refusal(repo, target);
        if (why !== null) refused.push(`${file} imports ${specifier}: ${why}`);
        if (!target.startsWith('website/')) outsideWebsite.push(target);
      }
    }
    expect(relative).toBeGreaterThan(100);
    expect(refused).toEqual([]);
    // So the patterns above find an import that leaves website/ (Base.astro imports the brand's tokens).
    expect(outsideWebsite).toContain('brand/tokens.css');
  });

  test('lets only files.ts and a fixed list of files that read website/ import node:fs, and only commit.ts and site.ts import child_process', () => {
    // import … from 'fs', import('fs') or require('fs'), with or without node: and /promises.
    const using = (module: string) => sources.filter((file) => new RegExp(String.raw`(?:\bfrom\s*|\bimport\(\s*|\brequire\(\s*)['"](?:node:)?${module}['"]`).test(read(file)));
    expect(using(String.raw`fs(?:\/promises)?`)).toEqual([
      'src/components/Head.astro',
      'src/lib/agents/copies.ts',
      'src/lib/brand.ts',
      'src/lib/demos.ts',
      'src/lib/installer-output.ts',
      'src/lib/release.ts',
      'src/lib/repo/catalog.ts',
      'src/lib/repo/files.ts',
    ]);
    // commit.ts for the commit's hash, and site.ts for the release tags (versionTags), never a file's content.
    expect(using('child_process')).toEqual(['src/lib/repo/commit.ts', 'src/site.ts']);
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
  /**
   * What the script decides, given the last deployment's commit (0 skips, 1 builds), and why. Vercel
   * runs it from website/; `from` runs it from another folder of the throwaway repository.
   */
  const decides = (previous: string | undefined, from = 'website') => {
    const env = gitEnv();
    delete env['VERCEL_GIT_PREVIOUS_SHA'];
    if (previous !== undefined) env['VERCEL_GIT_PREVIOUS_SHA'] = previous;
    const script = path.relative(path.join(folder, from), path.join(folder, 'website', 'scripts', 'ignore-build.sh'));
    const result = spawnSync('sh', [script], { cwd: path.join(folder, from), env, encoding: 'utf8' });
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
    expect(decides(before)).toEqual({ status: 0, said: `ignore-build: skipping, because nothing the site is built from has changed since ${before}.` });
  });

  test('builds when the site itself or any input changed', () => {
    const changed = ['website/src/page.astro', ...REPOSITORY_INPUTS.map((input) => (isFolder(input) ? `${input}/changed.txt` : input))];
    for (const file of changed) {
      const before = git('rev-parse', 'HEAD');
      commit(file);
      expect(decides(before), file).toEqual({ status: 1, said: `ignore-build: building, because the site or a file it is built from has changed since ${before}.` });
    }
  });

  test("builds when it can't tell: no earlier deployment, no full hash, or a commit the clone doesn't have", () => {
    const none = { status: 1, said: 'ignore-build: building, because Vercel named no earlier successful deployment of this branch to compare with (VERCEL_GIT_PREVIOUS_SHA is empty).' };
    expect(decides(undefined)).toEqual(none);
    expect(decides('')).toEqual(none);
    for (const odd of ['HEAD', git('rev-parse', '--short', 'HEAD'), 'B'.repeat(40), `${'b'.repeat(40)} `]) {
      expect(decides(odd), odd).toEqual({ status: 1, said: `ignore-build: building, because VERCEL_GIT_PREVIOUS_SHA is ${odd}, not a commit's full hash.` });
    }
    const missing = 'b'.repeat(40);
    expect(decides(missing)).toEqual({
      status: 1,
      said: `ignore-build: building, because git can't find ${missing}, the last successful deployment's commit, in this clone. git: fatal: Not a valid object name ${missing}^{commit}`,
    });
  });

  test("builds when git can't compare the two commits, and says so", () => {
    // From the repository's root, the script's ../ paths are outside the repository, so git diff fails.
    const before = git('rev-parse', 'HEAD');
    expect(decides(before, '.')).toEqual({ status: 1, said: `ignore-build: building, because git could not compare this commit with ${before}.` });
  });
});
