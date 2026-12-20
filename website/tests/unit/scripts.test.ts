import { spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, test } from 'vitest';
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
