import { writeFileSync } from 'node:fs';
import path from 'node:path';
import { afterEach, describe, expect, test, vi } from 'vitest';
import { loadDemos } from '../../src/lib/demos.ts';
import { loadRepository, skillFileKind } from '../../src/lib/repo/index.ts';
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

  test('nothing in a copy whose install.py ends its lines with \\r\\n, as Git on Windows may write them', () => {
    expect(repositoryProblems((f) => f.edit('install.py', (text) => text.replace(/\n/g, '\r\n')))).toBe('');
  });

  test('a carriage return alone in install.py, which Python reads as a line end and the site would not', () => {
    const f = copy();
    f.edit('install.py', (text) => text.replace('\n', '\r'));
    expect(() => loadRepository(f.root, f.website)).toThrow('install.py line 1 has a carriage return with no newline after it');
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
      'any other change to a skill since its entry was checked',
      (f) => f.edit('skills/retro/SKILL.md', (t) => `${t}\nOne more line.\n`),
      /skills\.retro\.reviewed: skills\/retro has changed since this entry was checked against it \(fingerprint [0-9a-f]{12}, now [0-9a-f]{12}\)\. Reread the entry against the skill, update what no longer holds, then run npm run review:skills -- retro in website\//,
    ],
    [
      'a file in a skill folder the site has no words for',
      (f) => writeFileSync(path.join(f.root, 'skills', 'retro', 'notes.bin'), 'x'),
      /skills\/retro\/notes\.bin: the site calls each file in a skill's folder instructions, an agent entry, a script or a document/,
    ],
    [
      'a quote that is no longer in its skill',
      (f) => f.edit('skills/panel/SKILL.md', (t) => replaceOnce(t, 'Lead with the verdict and most consequential finding.', 'Lead with the verdict.')),
      /skills\.panel\.outputEvidence\[0\]: "Lead with the verdict and most consequential finding/,
    ],
    [
      'a stopping-point phrase its source does not use',
      (f) => f.edit('website/src/data/skills.yaml', (t) => replaceOnce(t, '  - phrase: local only\n', '  - phrase: keep it local\n')),
      /stoppingPoints\[1\]\.say\[0\]: "keep it local" no longer appears in README\.md/,
    ],
    [
      'a stopping point that does not go further than the one before',
      (f) => f.edit('website/src/data/skills.yaml', (t) => replaceOnce(t, '  label: Open PR\n  stages: 3\n', '  label: Open PR\n  stages: 2\n')),
      /stoppingPoints\[2\]\.stages: each stopping point must go further than the one before it/,
    ],
    [
      'a full run that is said to stop before the last stage',
      (f) => f.edit('website/src/data/skills.yaml', (t) => replaceOnce(t, '  label: Merge and clean up\n  stages: 5\n', '  label: Merge and clean up\n  stages: 4\n')),
      /the last one should go through all 5 stages, not 4/,
    ],
    [
      "a label that isn't in the skill's instructions",
      (f) => f.edit('website/src/data/skills.yaml', (t) => replaceOnce(t, '      - FINDINGS\n', '      - ISSUES\n')),
      /skills\.panel\.vocabulary\.terms\[1\]: "ISSUES"/,
    ],
    [
      'an example prompt cut short',
      (f) => f.edit('website/src/data/skills.yaml', (t) => replaceOnce(t, "    prompt: 'deliver Fix issue #42.'\n", "    prompt: 'deliver Fix issue'\n")),
      /stoppingPoints\[3\]\.example: "deliver Fix issue" is not a whole code span or line in README\.md/,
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

  test('a # that YAML would read as a comment, by stopping', () => {
    const f = copy();
    f.edit('website/src/data/skills.yaml', (t) => replaceOnce(t, "    prompt: 'deliver Fix issue #42.'\n", '    prompt: deliver Fix issue #42.\n'));
    expect(() => loadRepository(f.root, f.website)).toThrow(/skills\.yaml:\d+: "#42\." after "deliver Fix issue" is a YAML comment/);
  });

  test('a README compatibility cell outside its fixed wording, by stopping', () => {
    const f = copy();
    f.edit('README.md', (t) => replaceOnce(t, '| Codex CLI 0.162.1 | All 17 | `prune` | `spawn_agent` | 2026-12-14 |', '| Codex CLI 0.162.1 | All 17 | `prune` | `spawn_agent` | mid-December |'));
    expect(() => loadRepository(f.root, f.website)).toThrow(/"Checked" for Codex CLI 0\.162\.1 should be a date/);
  });
});

describe("a skill folder's files", () => {
  test.each([
    ['SKILL.md', 'instructions'],
    ['agents/openai.yaml', 'agent entry'],
    ['references/checklist.md', 'document'],
    ['scripts/README.md', 'document'],
    ['scripts/delete_local.py', 'script'],
    ['scripts/run', 'script'],
    ['scripts/SHA256SUMS', 'checksums'],
    ['check.sh', 'script'],
    ['notes.txt', null],
    ['assets/logo.png', null],
  ])('%s is described as %s', (name, kind) => {
    expect(skillFileKind(name)).toBe(kind);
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
  const readme = 'website/src/data/demos/README.md';
  const cases: [string, (f: Fixture) => void, RegExp][] = [
    ['steps out of order', (f) => f.edit(yaml, (t) => replaceOnce(t, '      - n: 8\n', '      - n: 3\n')), /\(ci\): steps must be distinct step numbers in increasing order/],
    ['a step that was never recorded', (f) => f.edit(yaml, (t) => replaceOnce(t, '      - n: 34\n', '      - n: 999\n')), /\(ci\): step 999 is not a step of ci/],
    ['a result with a number its report does not give', (f) => f.edit(yaml, (t) => replaceOnce(t, 'Nine regressions still pass all 82.', 'Nine regressions still pass all 83.')), /\(coverage\) result\.headline: .* says 83, which the recording doesn't/],
    ['a result list item with a number its report does not give', (f) => f.edit(yaml, (t) => replaceOnce(t, 'where: install.py:387', 'where: install.py:388')), /\(coverage\) result\.facts\[0\]: .* says 388/],
    ['a step finding with a number the step does not give', (f) => f.edit(yaml, (t) => replaceOnce(t, 'in 696 seconds.', 'in 69 seconds.')), /\(coverage\) step 36: .* says 69,/],
    ['a step count that differs from the recording', (f) => f.edit(yaml, (t) => replaceOnce(t, 'Read-only. 44 steps,', 'Read-only. 45 steps,')), /\(ci\) touched: .* says 45,/],
    ['a prompt that differs from the recording', (f) => f.edit(yaml, (t) => replaceOnce(t, "prompt: '/ci Diagnose the failures on PR #21.'", "prompt: '/ci Diagnose PR #21.'")), /\(ci\): the prompt is not in src\/data\/demos\/README\.md/],
    ['a prompt that runs another skill', (f) => f.edit(yaml, (t) => replaceOnce(t, "prompt: '/ci Diagnose the failures on PR #21.'", "prompt: '/panel Diagnose the failures on PR #21.'")), /\(ci\): the prompt should start with \/ci or \$ci/],
    ['a caveat with a figure the recording notes do not give', (f) => f.edit(yaml, (t) => replaceOnce(t, 'logs after 90 days by default', 'logs after 91 days by default')), /\(ci\) caveats\[2\]\.text: .* says 91,/],
    [
      "a caveat with a figure from another run's note",
      (f) => {
        f.edit(readme, (t) => replaceOnce(t, 'Entries 70 to 96 re-check', 'Entries 70 to 96 (4242) re-check'));
        f.edit(yaml, (t) => replaceOnce(t, 'logs after 90 days by default', 'logs after 4242 days by default'));
      },
      /\(ci\) caveats\[2\]\.text: .* says 4242,/,
    ],
    [
      'a caveat quote that two notes hold',
      (f) => f.edit(readme, (t) => replaceOnce(t, 'Steps that called the GitHub API have no excerpt.', 'Steps that called the GitHub API have no excerpt. No excerpts.')),
      /\(coverage\) caveats\[1\]: caveat quote is in 2 notes under "Caveats to keep visible on the site"/,
    ],
    ['a caveat title with a figure the recording notes do not give', (f) => f.edit(yaml, (t) => replaceOnce(t, 'title: Entries 1 to 66 were', 'title: Entries 1 to 67 were')), /\(coverage\) caveats\[0\]\.title: .* says 67,/],
    ['a caveat the recording notes never made', (f) => f.edit(yaml, (t) => replaceOnce(t, 'quote: Steps that called the GitHub API have no excerpt.', 'quote: Every step has output.')), /caveat quote not found .*Every step has output/],
    ['a run of a skill that does not exist', (f) => f.edit(yaml, (t) => replaceOnce(t, '    skill: ci\n', '    skill: cii\n')), /there is no skills\/cii\/SKILL\.md/],
    ['a run of a skill outside skills/', (f) => f.edit(yaml, (t) => replaceOnce(t, '    skill: ci\n', '    skill: ../evals\n')), /there is no skills\/\.\.\/evals\/SKILL\.md/],
    ['two runs with one id', (f) => f.edit(yaml, (t) => replaceOnce(t, '  - id: coverage\n', '  - id: ci\n')), /more than one demo has the id ci/],
    ['a long output with no lines named', (f) => f.edit(yaml, (t) => replaceOnce(t, '        lines: [[30, 35]]\n', '')), /\(ci\) step 12: the output has \d+ lines, more than the 12/],
    ['lines named for a step with no output', (f) => f.edit(yaml, (t) => replaceOnce(t, "only test (macos-latest, 3.9) failed.'\n", "only test (macos-latest, 3.9) failed.'\n        lines: [[1, 1]]\n")), /\(ci\) step 9: names lines, but the step has no output/],
    ['a note on a run the site no longer finds', (f) => f.edit(readme, (t) => replaceOnce(t, '- **coverage-installer.** ', '- **coverage.** ')), /\(coverage\): a caveat names entries 1 to 66, which the log does not mark/],
    [
      'a range of entries in a note on no run of the site',
      (f) => f.edit(readme, (t) => replaceOnce(t, '- **coverage-installer.** ', '- **coverage.** ')),
      /the note headed \*\*coverage\.\*\* names entries 1 to 66, but the site marks entries only from the note headed with the folder of one of its runs \(coverage-installer, panel, ci\)/,
    ],
    [
      'a range of entries in a note with no head',
      (f) => f.edit(readme, (t) => replaceOnce(t, '- **coverage-installer.** ', '- ')),
      /a note under "Caveats to keep visible on the site" with no \*\*<folder>\.\*\* head names entries 1 to 66, but the site marks entries only from the note headed with the folder of one of its runs/,
    ],
    ['two notes on one run', (f) => f.edit(readme, (t) => replaceOnce(t, '- **Linux only.**', '- **panel.** Another note.\n- **Linux only.**')), /has 2 notes headed \*\*panel\.\*\*, and the site reads only the first/],
    ['a README without the caveats heading', (f) => f.edit(readme, (t) => replaceOnce(t, '## Caveats to keep visible on the site\n', '## Caveats\n')), /has no section "Caveats to keep visible on the site", which the caveats quote/],
    ['a platform the notes do not name', (f) => f.edit(yaml, (t) => replaceOnce(t, '  platform: Linux\n', '  platform: macOS\n')), /doesn't say "\*\*macOS only\.\*\*"/],
  ];

  for (const [name, edit, expected] of cases) {
    test(name, () => {
      expect(demoProblems(edit)).toMatch(expected);
    });
  }

  test("but not a figure that the caveat's own note gives, though the report doesn't", () => {
    const problems = demoProblems((f) => {
      f.edit(readme, (t) => replaceOnce(t, '(90 days by default), so the run links', '(90 days by default) and keep none past 4242 days, so the run links'));
      f.edit(yaml, (t) => replaceOnce(t, 'logs after 90 days by default, so', 'logs after 90 days by default, and keeps none past 4242 days, so'));
    });
    expect(problems).toBe('');
  });

  test('nor a note wrapped over two lines', () => {
    expect(demoProblems((f) => f.edit(readme, (t) => replaceOnce(t, 'Actions logs expire on GitHub (90', 'Actions logs expire on GitHub\n  (90')))).toBe('');
  });

  test('a demos.yaml that breaks its schema, naming the file', () => {
    const f = copy();
    f.edit(yaml, (t) => replaceOnce(t, '  date: 2026-12-20\n', '  date: yesterday\n'));
    expect(() => loadDemos(f.website)).toThrow(/website\/src\/data\/demos\.yaml does not match its schema:\n {2}recording\.date/);
  });
});
