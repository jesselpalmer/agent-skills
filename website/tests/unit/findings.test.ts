import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, test } from 'vitest';
import { boldLeads, coverageGaps, firstRef, firstSentence, panelFindings, refText, reportSection } from '../../src/lib/findings.ts';

const demos = path.resolve('src/data/demos');
const panel = readFileSync(path.join(demos, 'panel/report.md'), 'utf8');
const coverage = readFileSync(path.join(demos, 'coverage-installer/report.md'), 'utf8');

describe('reading a report', () => {
  test('a section runs to the next ## heading', () => {
    expect(reportSection('# T\n\n## A\none\n### sub\ntwo\n## B\nthree', 'A')).toBe('one\n### sub\ntwo');
    expect(reportSection('## A\nlast', 'A')).toBe('last');
    expect(() => reportSection('## A\n', 'B')).toThrow(/no section "## B"/);
  });

  test('code references give the file and lines', () => {
    expect(firstRef('see `install.py:395-396` and `install.py:12`')).toEqual({ path: 'install.py', from: 395, to: 396 });
    expect(firstRef('`tests/test_install.py:297-299`')).toEqual({ path: 'tests/test_install.py', from: 297, to: 299 });
    expect(refText({ path: 'install.py', from: 21, to: 21 })).toBe('install.py:21');
    expect(() => firstRef('no reference')).toThrow(/No code reference/);
  });

  test('a period inside a code span does not end a sentence', () => {
    expect(firstSentence('A skill is installed although its `SKILL.md` is a symlink. More.')).toBe('A skill is installed although its `SKILL.md` is a symlink.');
  });

  test('bold leads lose their final period', () => {
    expect(boldLeads('- **macOS and disks.** More.\n- **Python 3.9 and 3.15**, the versions.')).toEqual(['macOS and disks', 'Python 3.9 and 3.15']);
  });
});

describe('the recorded reports', () => {
  test('the panel review lists six findings, each pointing at code', () => {
    const { findings, checked, unverified } = panelFindings(panel, { 1: 'Raised by all three reviewers.' });
    expect(findings.map((f) => f.number)).toEqual([1, 2, 3, 4, 5, 6]);
    expect(findings[0]).toMatchObject({ title: 'A linked skills folder is written through without saying where it leads.', ref: { path: 'install.py', from: 395, to: 396 }, note: 'Raised by all three reviewers.' });
    expect(findings[4]?.ref.path).toBe('tests/test_install.py');
    expect(checked).toMatch(/^All are low severity\. I reproduced/);
    expect(unverified).toContain('macOS and case-insensitive disks');
  });

  test('a note the finding no longer says stops the build', () => {
    expect(() => panelFindings(panel, { 2: 'Raised by all three reviewers.' })).toThrow(/Finding 2 of the panel report no longer says/);
  });

  test('the coverage audit lists nine gaps in its own order, each pointing at code', () => {
    const { gaps, confirmed, unverified } = coverageGaps(coverage);
    expect(gaps.map((g) => g.number)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9]);
    expect(gaps[0]).toMatchObject({ title: 'The installer stops working when it is run through a symlinked path.', ref: { path: 'install.py', from: 21, to: 21 } });
    expect(gaps[3]?.title).toBe('A skill is installed although its `SKILL.md` is a symlink to a file outside the checkout.');
    expect(confirmed).toMatch(/^I made the change in a copy of the checkout/);
    expect(confirmed).toMatch(/fails with the change\.$/);
    expect(unverified).toEqual(expect.arrayContaining(['Python 3.9 and 3.15', 'Sampling']));
  });

  test('a gap without a Code line stops the build', () => {
    expect(() => coverageGaps(coverage.replace('- **Code:** `install.py:21`', '- **Where:** `install.py:21`'))).toThrow(/no Code line for gap 1/);
  });
});
