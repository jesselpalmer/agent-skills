import { describe, expect, test } from 'vitest';
import { checkCatalog, loadCatalog } from '../../src/lib/repo/catalog.ts';
import { repoRoot } from '../../src/lib/repo/files.ts';

const root = repoRoot();
const catalog = loadCatalog();
const names = Object.keys(catalog.skills);
const copy = () => structuredClone(catalog);

describe('the catalog check', () => {
  test('accepts the catalog as it is', () => {
    expect(checkCatalog(catalog, root, names)).toEqual([]);
  });

  test('catches a quote its source file does not contain', () => {
    const changed = copy();
    const triage = changed.skills['triage'];
    if (triage === undefined) throw new Error('triage is missing');
    triage.reachEvidence.quote = 'Triage may edit anything it likes.';
    expect(checkCatalog(changed, root, names).join('\n')).toMatch(/triage\.reachEvidence/);
  });

  test('catches a skill missing from the catalog, and one that does not exist', () => {
    const changed = copy();
    const { panel, ...rest } = changed.skills;
    changed.skills = { ...rest, ghost: panel! };
    const problems = checkCatalog(changed, root, names).join('\n');
    expect(problems).toMatch(/panel/);
    expect(problems).toMatch(/ghost/);
  });

  test('catches a related skill that does not exist', () => {
    const changed = copy();
    changed.skills['ci']?.related.push({ skill: 'nonexistent', basis: 'test' });
    expect(checkCatalog(changed, root, names).join('\n')).toMatch(/nonexistent/);
  });
});
