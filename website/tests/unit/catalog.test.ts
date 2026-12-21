import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { describe, expect, test } from 'vitest';
import { checkCatalog, loadCatalog, uncitable, type Catalog, type CatalogSkill } from '../../src/lib/repo/catalog.ts';
import { exists, listFolders, repoRoot } from '../../src/lib/repo/files.ts';

const root = repoRoot();
const catalog = loadCatalog();
// The skills that exist, from the repository, not from the catalog being checked.
const names = listFolders(root, 'skills').filter((name) => exists(root, `skills/${name}/SKILL.md`));

/** A copy of the catalog with one skill's entry changed. */
function withSkill(name: string, change: (entry: CatalogSkill) => void): Catalog {
  const changed = structuredClone(catalog);
  const entry = changed.skills[name];
  if (entry === undefined) throw new Error(`${name} is missing from the catalog`);
  change(entry);
  return changed;
}

const problems = (data: Catalog) => checkCatalog(data, root, names).join('\n');

describe('the catalog check', () => {
  test('accepts the catalog as it is', () => {
    expect(checkCatalog(catalog, root, names)).toEqual([]);
  });

  const quoteKinds: [string, Catalog, RegExp][] = [
    ['a reach quote', withSkill('triage', (e) => (e.reachEvidence.quote = 'Triage may edit anything it likes.')), /skills\.triage\.reachEvidence:/],
    ['a change it can make', withSkill('deliver', (e) => (e.canModify[0]!.evidence.quote = 'Deliver may do anything.')), /skills\.deliver\.canModify\[0\]:/],
    ["a thing it won't do", withSkill('prune', (e) => (e.never[0]!.quote = 'Prune deletes everything.')), /skills\.prune\.never\[0\]:/],
    ['a phrase that narrows a run, ignoring case', withSkill('deliver', (e) => (e.modifiers[0]!.say = 'please be careful')), /skills\.deliver\.modifiers\[0\]\.say:/],
    ['an example prompt', withSkill('ci', (e) => e.examples.push({ prompt: 'ci Make it green somehow.', source: 'README.md' })), /skills\.ci\.examples\[\d+\]:/],
    ['a report section', withSkill('triage', (e) => (e.outputSections![0] = 'Things to do')), /skills\.triage\.outputSections\[0\]:/],
    ['a label meaning', withSkill('panel', (e) => (e.vocabulary!.meanings!['CLEAN'] = 'when it looks fine.')), /skills\.panel\.vocabulary\.meanings\.CLEAN:/],
  ];
  for (const [what, data, expected] of quoteKinds) {
    test(`catches ${what} its source no longer contains`, () => {
      expect(problems(data)).toMatch(expected);
    });
  }

  test('catches a meaning for a label the skill does not use', () => {
    const data = withSkill('panel', (e) => (e.vocabulary!.meanings!['MAYBE'] = 'when unsure.'));
    expect(problems(data)).toMatch(/"MAYBE" is not one of the terms/);
  });

  test('catches a quote from a file that does not exist', () => {
    const data = withSkill('ci', (e) => (e.reachEvidence.source = 'skills/ci/NOTES.md'));
    expect(problems(data)).toMatch(/skills\.ci\.reachEvidence: cites skills\/ci\/NOTES\.md, which does not exist/);
  });

  test('reports a file outside the inputs as a problem, without stopping the check', () => {
    const outside = /cites AGENTS\.md, which is not one of the inputs in src\/lib\/repo\/inputs\.ts/;
    expect(problems(withSkill('ci', (e) => (e.reachEvidence.source = 'AGENTS.md')))).toMatch(new RegExp(`skills\\.ci\\.reachEvidence: ${outside.source}`));
    expect(problems(withSkill('ci', (e) => e.examples.push({ prompt: 'ci Make it green.', source: 'AGENTS.md' })))).toMatch(new RegExp(`skills\\.ci\\.examples\\[\\d+\\]: ${outside.source}`));
    const changed = structuredClone(catalog);
    changed.mergeRules.source = 'AGENTS.md';
    expect(problems(changed)).toMatch(new RegExp(`mergeRules\\.source: ${outside.source}`));
  });

  test("reports a claim that cites the site's own text, which would let a claim quote itself", () => {
    const data = withSkill('ci', (e) => (e.reachEvidence.source = 'website/README.md'));
    expect(problems(data)).toMatch(/skills\.ci\.reachEvidence: cites website\/README\.md, which is the site's own text\. Cite the file in the inputs/);
  });

  test('reports a claim that cites a folder', () => {
    const data = withSkill('ci', (e) => (e.reachEvidence.source = 'skills/ci'));
    expect(problems(data)).toMatch(/skills\.ci\.reachEvidence: cites skills\/ci, which is a folder\. Cite a file in it\./);
  });

  test("reports a claim that cites a symbolic link, to a file outside, to nothing, to the site's own text or to an input, since GitHub shows only where it points", () => {
    const tmp = mkdtempSync(path.join(tmpdir(), 'codepail-cite-links-'));
    try {
      // In tests/, where a real build would meet them: in a skill's folder, the skill's fingerprint
      // would stop first, listFiles on a link to nothing and readBytes on a link outside.
      mkdirSync(path.join(tmp, 'tests'));
      mkdirSync(path.join(tmp, 'website'));
      writeFileSync(path.join(tmp, 'AGENTS.md'), '# Agents\n');
      writeFileSync(path.join(tmp, 'LICENSE'), 'MIT License\n');
      writeFileSync(path.join(tmp, 'website', 'README.md'), 'MIT License\n');
      symlinkSync(path.join('..', 'AGENTS.md'), path.join(tmp, 'tests', 'linked.md'));
      symlinkSync('missing.md', path.join(tmp, 'tests', 'gone.md'));
      symlinkSync(path.join('..', 'website', 'README.md'), path.join(tmp, 'tests', 'site.md'));
      symlinkSync(path.join('..', 'LICENSE'), path.join(tmp, 'tests', 'license.md'));
      // No skill names, so nothing is fingerprinted: only the citations are checked against tmp.
      const cite = (source: string) => checkCatalog(withSkill('ci', (e) => (e.reachEvidence = { quote: 'MIT License', source })), tmp, []).join('\n');
      expect(cite('tests/linked.md')).toMatch(/skills\.ci\.reachEvidence: cites tests\/linked\.md, but tests\/linked\.md is read through a symbolic link as AGENTS\.md, which is outside/);
      expect(cite('tests/gone.md')).toMatch(/skills\.ci\.reachEvidence: cites tests\/gone\.md, but tests\/gone\.md is a symbolic link to missing\.md, which does not exist\./);
      expect(cite('tests/site.md')).toMatch(/skills\.ci\.reachEvidence: cites tests\/site\.md, which is read through a symbolic link as website\/README\.md, the site's own text\. Cite the file in the inputs that says it\./);
      expect(cite('tests/license.md')).toMatch(/skills\.ci\.reachEvidence: cites tests\/license\.md, which is read through a symbolic link as LICENSE\. Cite LICENSE itself, the file GitHub shows\./);
      expect(cite('LICENSE')).not.toMatch(/skills\.ci\.reachEvidence/);
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
  });

  test('stops on a source written any other way than from the repository root', () => {
    const text = readFileSync(path.join('src', 'data', 'skills.yaml'), 'utf8');
    for (const written of ['./README.md', 'skills/../README.md', '../README.md', '.', '/README.md', 'skills//ci/SKILL.md', 'skills/ci/', 'skills\\ci\\SKILL.md']) {
      const website = mkdtempSync(path.join(tmpdir(), 'codepail-catalog-'));
      try {
        mkdirSync(path.join(website, 'src', 'data'), { recursive: true });
        const changed = text.replace(/^(\s+source: )README\.md$/m, `$1${written}`);
        expect(changed, written).not.toBe(text);
        writeFileSync(path.join(website, 'src', 'data', 'skills.yaml'), changed);
        expect(() => loadCatalog(website), written).toThrow(/should be a path from the repository root, such as skills\/ci\/SKILL\.md/);
      } finally {
        rmSync(website, { recursive: true, force: true });
      }
    }
  });

  test('reports a path that is not written in normal form, which only a caller that skips the schema could pass', () => {
    for (const [written, normal] of [['./README.md', 'README.md'], ['skills//ci/SKILL.md', 'skills/ci/SKILL.md'], ['skills/ci/../ci/SKILL.md', 'skills/ci/SKILL.md']]) {
      expect(uncitable(root, written ?? ''), written).toBe(`cites ${written}, which should be written ${normal}, from the repository's root.`);
    }
    expect(uncitable(root, 'skills/ci/SKILL.md')).toBeNull();
  });

  test('stops on a phrase marked as not verbatim that still names a file that says it', () => {
    const text = readFileSync(path.join('src', 'data', 'skills.yaml'), 'utf8');
    const website = mkdtempSync(path.join(tmpdir(), 'codepail-catalog-'));
    try {
      mkdirSync(path.join(website, 'src', 'data'), { recursive: true });
      const changed = text.replace(/^(\s+)sayIsVerbatim: false\n/m, '$1sayIsVerbatim: false\n$1sayIn: README.md\n');
      expect(changed).not.toBe(text);
      writeFileSync(path.join(website, 'src', 'data', 'skills.yaml'), changed);
      expect(() => loadCatalog(website)).toThrow(/sayIn names the file that says it, so it has no use with sayIsVerbatim: false/);
    } finally {
      rmSync(website, { recursive: true, force: true });
    }
  });

  test('catches a stopping-point phrase its source does not use', () => {
    const changed = structuredClone(catalog);
    changed.stoppingPoints[2]!.alsoSaidAs = [{ phrase: 'merge it anyway', source: 'skills/deliver/SKILL.md' }];
    expect(problems(changed)).toMatch(/stoppingPoints\[2\]\.alsoSaidAs\[0\]:/);
  });

  test('catches a skill missing from the catalog, and one that does not exist', () => {
    const changed = structuredClone(catalog);
    const { panel, ...rest } = changed.skills;
    changed.skills = { ...rest, ghost: panel! };
    const found = problems(changed);
    expect(found).toMatch(/skills\.panel: missing/);
    expect(found).toMatch(/skills\.ghost: there is no skills\/ghost\/SKILL\.md/);
  });

  test('catches a related skill that does not exist', () => {
    const data = withSkill('ci', (e) => e.related.push({ skill: 'nonexistent', basis: 'editorial' }));
    expect(problems(data)).toMatch(/skills\.ci\.related\[\d+\]: no skill named nonexistent/);
  });
});
