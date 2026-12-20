import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, test } from 'vitest';
import { skillDigest } from '../../src/lib/repo/digest.ts';

describe("a skill's fingerprint", () => {
  const roots: string[] = [];
  afterEach(() => {
    for (const root of roots.splice(0)) rmSync(root, { recursive: true, force: true });
  });

  /** A repository whose skills/demo folder holds these files, and its root. */
  const skill = (files: Record<string, string | Buffer>) => {
    const root = mkdtempSync(path.join(tmpdir(), 'codepail-digest-'));
    roots.push(root);
    for (const [file, text] of Object.entries(files)) {
      const full = path.join(root, 'skills', 'demo', file);
      mkdirSync(path.dirname(full), { recursive: true });
      writeFileSync(full, text);
    }
    return root;
  };
  /** The fingerprint of a skill folder holding these files. */
  const fingerprint = (files: Record<string, string | Buffer>) => skillDigest(skill(files), 'demo');

  test('changes with the text, the name or the presence of any file in the folder', () => {
    const before = fingerprint({ 'SKILL.md': 'a\n', 'references/x.md': 'b\n' });
    expect(before).toMatch(/^[0-9a-f]{12}$/);
    expect(fingerprint({ 'SKILL.md': 'a\n', 'references/x.md': 'b\n' })).toBe(before);
    expect(fingerprint({ 'SKILL.md': 'a\n', 'references/x.md': 'c\n' })).not.toBe(before);
    expect(fingerprint({ 'SKILL.md': 'a\n', 'references/y.md': 'b\n' })).not.toBe(before);
    expect(fingerprint({ 'SKILL.md': 'a\n' })).not.toBe(before);
  });

  test('ignores line endings, dotfiles, Python bytecode and what editors and merges leave behind', () => {
    const before = fingerprint({ 'SKILL.md': 'a\nb\n', 'scripts/helper.py': 'x\n' });
    const after = fingerprint({
      'SKILL.md': 'a\r\nb\r\n',
      'scripts/helper.py': 'x\n',
      '.DS_Store': 'finder',
      '.SKILL.md.swp': 'vim',
      'SKILL.md~': 'backup',
      'SKILL.md.orig': 'merge',
      'SKILL.md.rej': 'patch',
      'Thumbs.db': 'windows',
      'scripts/__pycache__/helper.cpython-313.pyc': 'bytecode',
      'scripts/helper.pyc': 'bytecode',
    });
    expect(after).toBe(before);
  });

  test('reads files as bytes, so files that are not text still count', () => {
    const before = fingerprint({ 'SKILL.md': 'a\n', 'assets/logo.png': Buffer.from([0x89, 0x50, 0xff, 0xfe]) });
    expect(fingerprint({ 'SKILL.md': 'a\n', 'assets/logo.png': Buffer.from([0x89, 0x50, 0xff, 0xfd]) })).not.toBe(before);
  });

  test('counts a link to a file as that file, and stops on a link to a folder', () => {
    const before = fingerprint({ 'SKILL.md': 'a\n', 'references/x.md': 'b\n' });
    const linked = skill({ 'SKILL.md': 'a\n', 'shared.md': 'b\n' });
    mkdirSync(path.join(linked, 'skills', 'demo', 'references'));
    symlinkSync(path.join(linked, 'skills', 'demo', 'shared.md'), path.join(linked, 'skills', 'demo', 'references', 'x.md'));
    rmSync(path.join(linked, 'skills', 'demo', 'shared.md'));
    expect(() => skillDigest(linked, 'demo')).toThrow();
    writeFileSync(path.join(linked, 'skills', 'demo', 'shared.md'), 'b\n');
    const withShared = fingerprint({ 'SKILL.md': 'a\n', 'references/x.md': 'b\n', 'shared.md': 'b\n' });
    expect(skillDigest(linked, 'demo')).toBe(withShared);
    expect(withShared).not.toBe(before);

    const folder = skill({ 'SKILL.md': 'a\n', 'references/x.md': 'b\n' });
    symlinkSync(path.join(folder, 'skills', 'demo', 'references'), path.join(folder, 'skills', 'demo', 'docs'));
    expect(() => skillDigest(folder, 'demo')).toThrow('skills/demo/docs links to a folder. Copy its files in instead.');
  });
});
