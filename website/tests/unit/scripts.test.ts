import { spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, test } from 'vitest';
import { loadRepository } from '../../src/lib/repo/index.ts';
import { setReviewed } from '../../scripts/review-skills.mjs';
import { fixture, replaceOnce, type Fixture } from './fixture.ts';

const run = (script: string, ...args: string[]) => spawnSync(process.execPath, [path.join('scripts', script), ...args], { encoding: 'utf8' });

describe('the recorded installer output', () => {
  let copy: Fixture | undefined;
  afterEach(() => copy?.cleanup());

  test('is what install.py prints now', () => {
    const result = run('capture-installer.mjs', '--check');
    expect(result.stderr).toBe('');
    expect(result.stdout).toBe('Installer output OK: 3 runs match.\n');
    expect(result.status).toBe(0);
  });

  test('goes stale when the installer prints something else', () => {
    copy = fixture();
    copy.edit('install.py', (text) => replaceOnce(text, 'say("Would link",', 'say("Would add",'));
    const result = run('capture-installer.mjs', '--check', '--root', copy.root);
    expect(result.status).toBe(1);
    expect(result.stderr).toMatch(/dry-run-ci\.txt is not what install\.py prints now, which is:\n\$ python3 install\.py --dry-run ci\n/);
    expect(result.stderr).toMatch(/Would add +\/home\/you\/\.agents\/skills\/panel -> \/home\/you\/codepail\/skills\/panel/);
    expect(result.stderr).toMatch(/Run npm run capture:installer to save the new output/);
  });
});

describe('the brand files in public/', () => {
  let folder: string | undefined;
  afterEach(() => {
    if (folder !== undefined) rmSync(folder, { recursive: true, force: true });
  });

  test('are copies of brand/', () => {
    const result = run('sync-brand.mjs', '--check');
    expect(result.stderr).toBe('');
    expect(result.stdout).toMatch(/^Brand files OK: \d+ copies match brand\/\.\n$/);
  });

  test('go stale when a brand file changes or a copy is missing', () => {
    folder = mkdtempSync(path.join(tmpdir(), 'codepail-brand-'));
    const brand = path.join(folder, 'brand');
    const pub = path.join(folder, 'public');
    cpSync(path.resolve('..', 'brand'), brand, { recursive: true });
    const sync = run('sync-brand.mjs', '--brand', brand, '--public', pub);
    expect(sync.status).toBe(0);
    expect(run('sync-brand.mjs', '--check', '--brand', brand, '--public', pub).status).toBe(0);

    writeFileSync(path.join(brand, 'favicon', 'icon.svg'), '<svg xmlns="http://www.w3.org/2000/svg"/>');
    rmSync(path.join(pub, 'social', 'og-image.png'));
    const check = run('sync-brand.mjs', '--check', '--brand', brand, '--public', pub);
    expect(check.status).toBe(1);
    expect(check.stderr).toBe(
      [
        'public/icon.svg is not a copy of brand/favicon/icon.svg.',
        'public/social/og-image.png is not a copy of brand/social/og-image.png.',
        'Run npm run sync:brand to copy the brand files into public/.',
        '',
      ].join('\n'),
    );
  });
});

describe('recording a review of a skill', () => {
  let copy: Fixture | undefined;
  afterEach(() => copy?.cleanup());

  test('clears the problem a changed skill causes, and only for the skills named', () => {
    copy = fixture();
    const data = path.join(copy.website, 'src', 'data', 'skills.yaml');
    copy.edit('skills/retro/SKILL.md', (text) => `${text}\nOne more line.\n`);
    copy.edit('skills/wrap/SKILL.md', (text) => `${text}\nOne more line.\n`);
    expect(loadRepository(copy.root, copy.website).problems.join('\n')).toMatch(/skills\.retro\.reviewed: skills\/retro has changed/);

    const result = run('review-skills.mjs', '--root', copy.root, '--data', data, 'retro');
    expect(result.stderr).toBe('');
    expect(result.stdout).toMatch(/^skills\.retro\.reviewed: [0-9a-f]{12} -> [0-9a-f]{12}\n$/);
    expect(result.status).toBe(0);
    const problems = loadRepository(copy.root, copy.website).problems;
    expect(problems).toHaveLength(1);
    expect(problems[0]).toMatch(/skills\.wrap\.reviewed: skills\/wrap has changed/);
  });

  test('refuses to guess which skills were checked', () => {
    expect(run('review-skills.mjs').status).toBe(2);
    const unknown = run('review-skills.mjs', 'retrospective');
    expect(unknown.status).toBe(2);
    expect(unknown.stderr).toMatch(/^No skill named retrospective\. Skills: backlog, ci, /);
  });

  test('keeps the rest of the entry as written', () => {
    const text = 'jobs: []\nskills:\n  ci:\n    job: check\n\n    bare: x\n  wrap:\n    reviewed: \'aaaaaaaaaaaa\'\n    job: tidy\n';
    expect(setReviewed(text, 'ci', '0123456789ab')).toEqual({
      text: "jobs: []\nskills:\n  ci:\n    reviewed: '0123456789ab'\n    job: check\n\n    bare: x\n  wrap:\n    reviewed: 'aaaaaaaaaaaa'\n    job: tidy\n",
      before: undefined,
    });
    expect(setReviewed(text, 'wrap', '0123456789ab')).toEqual({
      text: "jobs: []\nskills:\n  ci:\n    job: check\n\n    bare: x\n  wrap:\n    reviewed: '0123456789ab'\n    job: tidy\n",
      before: 'aaaaaaaaaaaa',
    });
    expect(() => setReviewed(text, 'retro', '0123456789ab')).toThrow('src/data/skills.yaml has no entry for retro under skills:. Write one first.');
  });

  test('keeps Windows line endings in a file that has them', () => {
    const text = 'jobs: []\r\nskills:\r\n  ci:\r\n    job: check\r\n';
    expect(setReviewed(text, 'ci', '0123456789ab').text).toBe("jobs: []\r\nskills:\r\n  ci:\r\n    reviewed: '0123456789ab'\r\n    job: check\r\n");
  });
});
