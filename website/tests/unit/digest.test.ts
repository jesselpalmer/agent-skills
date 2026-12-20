import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, test } from 'vitest';
import { skillDigest } from '../../src/lib/repo/digest.ts';

describe("a skill's fingerprint", () => {
  const roots: string[] = [];
  afterEach(() => {
    for (const root of roots.splice(0)) rmSync(root, { recursive: true, force: true });
  });

  /** The fingerprint of a skill folder holding these files. */
  const fingerprint = (files: Record<string, string>) => {
    const root = mkdtempSync(path.join(tmpdir(), 'codepail-digest-'));
    roots.push(root);
    for (const [file, text] of Object.entries(files)) {
      const full = path.join(root, 'skills', 'demo', file);
      mkdirSync(path.dirname(full), { recursive: true });
      writeFileSync(full, text);
    }
    return skillDigest(root, 'demo');
  };

  test('changes with the text, the name or the presence of any file in the folder', () => {
    const before = fingerprint({ 'SKILL.md': 'a\n', 'references/x.md': 'b\n' });
    expect(before).toMatch(/^[0-9a-f]{12}$/);
    expect(fingerprint({ 'SKILL.md': 'a\n', 'references/x.md': 'b\n' })).toBe(before);
    expect(fingerprint({ 'SKILL.md': 'a\n', 'references/x.md': 'c\n' })).not.toBe(before);
    expect(fingerprint({ 'SKILL.md': 'a\n', 'references/y.md': 'b\n' })).not.toBe(before);
    expect(fingerprint({ 'SKILL.md': 'a\n' })).not.toBe(before);
  });

  test('ignores line endings, dotfiles and Python bytecode', () => {
    const before = fingerprint({ 'SKILL.md': 'a\nb\n', 'scripts/helper.py': 'x\n' });
    const after = fingerprint({
      'SKILL.md': 'a\r\nb\r\n',
      'scripts/helper.py': 'x\n',
      '.DS_Store': 'finder',
      'scripts/__pycache__/helper.cpython-313.pyc': 'bytecode',
      'scripts/helper.pyc': 'bytecode',
    });
    expect(after).toBe(before);
  });
});
