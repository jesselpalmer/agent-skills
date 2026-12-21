import { execFileSync } from 'node:child_process';
import { describe, expect, test } from 'vitest';
import { phraseSource } from '../../src/lib/content.ts';
import { loadRepository } from '../../src/lib/repo/index.ts';
import { listFolders, readText } from '../../src/lib/repo/files.ts';
import { installationOrder } from '../../src/lib/repo/installer.ts';

const repo = loadRepository();

describe('the repository the site is built from', () => {
  test('has no consistency problems', () => {
    expect(repo.problems).toEqual([]);
  });

  test("names each phrase's source by its kind, and stops on a file the site can't name", () => {
    // Every phrase in the catalog has a source the pages can name, whichever kinds it uses today.
    for (const skill of repo.skills) {
      for (const modifier of skill.catalog.modifiers) expect(() => phraseSource(skill, modifier), `${skill.name}: ${modifier.say}`).not.toThrow();
    }
    const skill = repo.skills.find((s) => s.catalog.modifiers.some((m) => m.sayIsVerbatim !== false));
    const modifier = skill?.catalog.modifiers.find((m) => m.sayIsVerbatim !== false);
    const other = repo.skills.find((s) => s !== skill);
    if (skill === undefined || modifier === undefined || other === undefined) throw new Error('The catalog has no quoted phrase to test with.');
    expect(phraseSource(skill, { ...modifier, sayIn: skill.path })).toMatchObject({ kind: 'skill', tag: 'SKILL.md' });
    expect(phraseSource(skill, { ...modifier, sayIn: 'README.md' })).toMatchObject({ kind: 'readme', tag: 'README' });
    expect(phraseSource(skill, { ...modifier, sayIn: 'tests/ci.md' })).toMatchObject({ kind: 'test', tag: 'tests/ci.md' });
    expect(phraseSource(skill, { ...modifier, sayIsVerbatim: false })).toEqual({ kind: 'described', tag: 'described', url: null });
    for (const file of ['CONTRIBUTING.md', other.path]) {
      expect(() => phraseSource(skill, { ...modifier, sayIn: file }), file).toThrow(/can name only the skill's own SKILL\.md, the README or a file in tests\//);
    }
  });

  test('gives every skill folder a page', () => {
    const folders = listFolders(repo.root, 'skills').sort();
    expect(folders.length).toBeGreaterThan(0);
    expect(repo.skills.map((skill) => skill.name).sort()).toEqual(folders);
  });

  test('puts every skill in exactly one job', () => {
    const placed = repo.jobs.flatMap((job) => job.skills.map((skill) => skill.name));
    expect(placed.sort()).toEqual(repo.skills.map((skill) => skill.name).sort());
  });

  test('gives every skill a reach level with its evidence', () => {
    const levels = new Set(repo.reach.map((level) => level.id));
    for (const skill of repo.skills) {
      expect(levels.has(skill.catalog.reach), skill.name).toBe(true);
      expect(skill.catalog.reachEvidence.quote.length, skill.name).toBeGreaterThan(0);
    }
  });

  test('describes read-only skills as changing nothing', () => {
    for (const skill of repo.skills.filter((s) => s.catalog.reach === 'reads')) {
      expect(skill.catalog.canModify, skill.name).toEqual([]);
    }
  });

  test('installs prerequisites in the same order as install.py', () => {
    const script = [
      'import json, sys',
      'sys.path.insert(0, sys.argv[1])',
      'import install',
      'print(json.dumps({name: install.installation_order([name]) for name in install.REQUIRES}))',
    ].join('\n');
    const output = execFileSync('python3', ['-c', script, repo.root], {
      encoding: 'utf8',
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
    });
    const python = JSON.parse(output) as Record<string, string[]>;
    expect(Object.keys(python).sort()).toEqual([...repo.requirements.keys()].sort());
    for (const [name, order] of Object.entries(python)) {
      expect(installationOrder(repo.requirements, [name]), name).toEqual(order);
    }
  });

  test('takes names, descriptions and Codex prompts from the skill files', () => {
    for (const skill of repo.skills) {
      const text = readText(repo.root, skill.path);
      expect(text, skill.name).toContain(`name: ${skill.name}`);
      expect(skill.description.length, skill.name).toBeGreaterThan(20);
      expect(skill.codexPrompt, skill.name).toMatch(/\S/);
    }
  });

  test('finds written test cases for every skill, from its own file or tests/workflows.md', () => {
    for (const skill of repo.skills) {
      expect(skill.checks?.scenarios.length, skill.name).toBeGreaterThan(0);
      expect(['tests/workflows.md', `tests/${skill.name}.md`], skill.name).toContain(skill.checks?.file);
    }
  });
});
