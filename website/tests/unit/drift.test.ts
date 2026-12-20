import { afterEach, describe, expect, test, vi } from 'vitest';
import { loadDemos } from '../../src/lib/demos.ts';
import { loadRepository } from '../../src/lib/repo/index.ts';
import { fixture, replaceOnce, type Fixture } from './fixture.ts';

/**
 * Every consistency check, shown failing: each case edits one source file in a copy of the
 * repository and expects the problem that names it. A check that stopped working would let the
 * site drift from the skills without anyone noticing.
 */
let current: Fixture | undefined;
afterEach(() => {
  current?.cleanup();
  current = undefined;
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

function copy(): Fixture {
  current = fixture();
  return current;
}

function repositoryProblems(edit: (f: Fixture) => void): string {
  const f = copy();
  edit(f);
  return loadRepository(f.root, f.website).problems.join('\n');
}

function demoProblems(edit: (f: Fixture) => void): string {
  const f = copy();
  edit(f);
  return loadDemos(f.website).problems.join('\n');
}

describe('the repository check catches', () => {
  test('nothing in an unedited copy', () => {
    expect(repositoryProblems(() => {})).toBe('');
  });

  const cases: [string, (f: Fixture) => void, RegExp][] = [
    [
      'a skill missing from install.py',
      (f) => f.edit('install.py', (t) => replaceOnce(t, '    "retro": (),\n', '')),
      /install\.py REQUIRES has no entry for retro/,
    ],
    [
      'a README "Also installs" cell that disagrees with install.py',
      (f) => f.edit('README.md', (t) => replaceOnce(t, "`deliver Fix issue #42 and leave the PR open.` | `panel`, `prune` |", "`deliver Fix issue #42 and leave the PR open.` | `panel` |")),
      /README\.md says deliver also installs panel, but install\.py installs panel, prune/,
    ],
    [
      'a skill whose name differs from its folder',
      (f) => f.edit('skills/retro/SKILL.md', (t) => replaceOnce(t, 'name: retro\n', 'name: retrospective\n')),
      /skills\/retro\/SKILL\.md is named retrospective; the folder is retro/,
    ],
    [
      'a skill without a workflow version',
      (f) => f.edit('skills/retro/SKILL.md', (t) => replaceOnce(t, '  workflow-version: "3"\n', '')),
      /skills\/retro\/SKILL\.md has no metadata\.workflow-version/,
    ],
    [
      'a "Skip" sentence the site can no longer find',
      (f) => f.edit('skills/deliver/SKILL.md', (t) => replaceOnce(t, 'existing PR. Skip ordinary edits', 'existing PR; Skip ordinary edits')),
      /mentions "Skip", but no sentence starts with it/,
    ],
    [
      'a test case table with a misspelled column',
      (f) => f.edit('tests/ci.md', (t) => t.replaceAll('| Prompt and facts | Expected behavior |', '| Prompt and facts | Expected behaviour |')),
      /tests\/ci\.md:\d+: a test case table needs two columns[\s\S]*ci has no test cases/,
    ],
    [
      'a test case row with an unescaped pipe',
      (f) => f.edit('tests/ci.md', (t) => replaceOnce(t, '| `ci` on a PR. An invalid source edit', '| `ci` on a PR. | An invalid source edit')),
      /tests\/ci\.md:\d+: this row has 3 cells, not 2/,
    ],
    [
      'a quote that is no longer in its skill',
      (f) => f.edit('skills/panel/SKILL.md', (t) => replaceOnce(t, 'Lead with the verdict and most consequential finding.', 'Lead with the verdict.')),
      /skills\.panel\.outputEvidence\[0\]: "Lead with the verdict and most consequential finding/,
    ],
    [
      'a stopping-point phrase its source does not use',
      (f) => f.edit('website/src/data/skills.yaml', (t) => replaceOnce(t, '  say: local only\n', '  say: keep it local\n')),
      /stoppingPoints\[1\]\.say: "keep it local" no longer appears in skills\/deliver\/SKILL\.md/,
    ],
    [
      "a label that isn't in the skill's instructions",
      (f) => f.edit('website/src/data/skills.yaml', (t) => replaceOnce(t, '      - FINDINGS\n', '      - ISSUES\n')),
      /skills\.panel\.vocabulary\.terms\[1\]: "ISSUES"/,
    ],
    [
      "a related skill whose stated reason doesn't hold",
      (f) =>
        f.edit('website/src/data/skills.yaml', (t) =>
          replaceOnce(t, '    - skill: reconcile\n      basis: named in its instructions\n', '    - skill: reconcile\n      basis: prerequisite\n'),
        ),
      /skills\.triage\.related\[0\]: reconcile is not "prerequisite"/,
    ],
  ];

  for (const [name, edit, expected] of cases) {
    test(name, () => {
      expect(repositoryProblems(edit)).toMatch(expected);
    });
  }

  test('a README compatibility cell outside its fixed wording, by stopping', () => {
    const f = copy();
    f.edit('README.md', (t) => replaceOnce(t, '| Codex CLI 0.162.1 | All 17 | `prune` | `spawn_agent` | 2026-12-14 |', '| Codex CLI 0.162.1 | All 17 | `prune` | `spawn_agent` | mid-December |'));
    expect(() => loadRepository(f.root, f.website)).toThrow(/"Checked" for Codex CLI 0\.162\.1 should be a date/);
  });
});

describe('a build', () => {
  test('stops on any problem, and builds with warnings when CODEPAIL_ALLOW_STALE=1', async () => {
    const f = copy();
    f.edit('skills/retro/SKILL.md', (t) => replaceOnce(t, 'name: retro\n', 'name: retrospective\n'));
    vi.stubEnv('CODEPAIL_REPO_ROOT', f.root);
    vi.stubEnv('CODEPAIL_DEV_SERVER', '');
    vi.resetModules();
    const { getRepository } = await import('../../src/lib/repo/index.ts');
    expect(() => getRepository()).toThrow(/is named retrospective/);

    vi.stubEnv('CODEPAIL_ALLOW_STALE', '1');
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    expect(getRepository().problems.join('\n')).toMatch(/is named retrospective/);
    expect(warn).toHaveBeenCalledWith(expect.stringMatching(/is named retrospective/));
  });
});

describe('the recorded runs check catches', () => {
  test('nothing in an unedited copy', () => {
    expect(demoProblems(() => {})).toBe('');
  });

  const yaml = 'website/src/data/demos.yaml';
  const cases: [string, (f: Fixture) => void, RegExp][] = [
    ['highlights out of order', (f) => f.edit(yaml, (t) => replaceOnce(t, 'highlights: [1, 4, 8,', 'highlights: [4, 1, 8,')), /\(ci\): highlights must be distinct step numbers in increasing order/],
    ['a highlight that was never recorded', (f) => f.edit(yaml, (t) => replaceOnce(t, '35, 40, 43]', '35, 40, 43, 999]')), /\(ci\): highlight 999 is not a step of ci/],
    ['a prompt that differs from the recording', (f) => f.edit(yaml, (t) => replaceOnce(t, "prompt: '/ci Diagnose the failures on PR #21.'", "prompt: '/ci Diagnose PR #21.'")), /\(ci\): the prompt is not in src\/data\/demos\/README\.md/],
    ['a caveat the recording notes never made', (f) => f.edit(yaml, (t) => replaceOnce(t, 'quote: Steps that called the GitHub API have no excerpt.', 'quote: Every step has output.')), /caveat quote not found .*Every step has output/],
    ['a run of a skill that does not exist', (f) => f.edit(yaml, (t) => replaceOnce(t, '    skill: ci\n', '    skill: cii\n')), /there is no skills\/cii\/SKILL\.md/],
    ['two runs with one id', (f) => f.edit(yaml, (t) => replaceOnce(t, '  - id: coverage\n', '  - id: ci\n')), /more than one demo has the id ci/],
    ['a platform the notes do not name', (f) => f.edit(yaml, (t) => replaceOnce(t, '  platform: Linux\n', '  platform: macOS\n')), /doesn't say "\*\*macOS only\.\*\*"/],
  ];

  for (const [name, edit, expected] of cases) {
    test(name, () => {
      expect(demoProblems(edit)).toMatch(expected);
    });
  }

  test('a demos.yaml that breaks its schema, naming the file', () => {
    const f = copy();
    f.edit(yaml, (t) => replaceOnce(t, '  date: 2026-12-20\n', '  date: yesterday\n'));
    expect(() => loadDemos(f.website)).toThrow(/website\/src\/data\/demos\.yaml does not match its schema:\n {2}recording\.date/);
  });
});
