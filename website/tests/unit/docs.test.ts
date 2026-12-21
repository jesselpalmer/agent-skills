import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, test } from 'vitest';
import { getRepository } from '../../src/lib/repo/index.ts';
import { readText } from '../../src/lib/repo/files.ts';
import { guideCommands, guideSentences, INSTALLER_HEADING, installerCommand, readmeCommandLines } from '../../src/lib/readme-content.ts';
import { invocationsFor } from '../../src/lib/invocation.ts';
import { cloneUrl, site } from '../../src/site.ts';

const repo = getRepository();
const readme = readText(repo.root, 'README.md');

describe('commands the site offers match the README', () => {
  test('the install commands on the home page are the README install block', () => {
    expect(readmeCommandLines(INSTALLER_HEADING)).toEqual([`git clone ${cloneUrl}`, `cd ${site.repo.name}`, 'python3 install.py']);
  });

  test('pages add skill names and options to the installer the way the README documents', () => {
    expect(readme).toContain('To select a subset, add skill names to the command.');
    expect(readme).toContain('preview with `python3 install.py --dry-run coordinate`');
    expect(installerCommand('ci')).toBe('python3 install.py ci');
    expect(installerCommand('--dry-run')).toBe('python3 install.py --dry-run');
  });

  test('no page or component writes the installer command by hand', () => {
    // They get it from installerCommand, so a change to the README's install block reaches every page.
    const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((file) => /\.(?:astro|ts)$/.test(file));
    const code = (file: string) => readFileSync(path.join('src', file), 'utf8').replace(/\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|\/\/[^\n]*/g, '');
    const byHand = files.filter((file) => file !== path.join('lib', 'readme-content.ts') && /python3? install\.py/.test(code(file)));
    expect(byHand).toEqual([]);
  });

  test("each skill's run command follows the README's table for that agent", () => {
    const deliver = repo.byName.get('deliver');
    if (deliver === undefined) throw new Error('deliver is missing');
    const runs = invocationsFor('deliver', 'Fix issue #42.', repo.readme.invocation);
    const byAgent = new Map(runs.flatMap((run) => run.agents.map((agent) => [agent, run])));
    expect(byAgent.get('Claude Code')).toMatchObject({ style: 'slash', command: '/deliver Fix issue #42.' });
    expect(byAgent.get('Codex')).toMatchObject({ style: 'dollar', command: '$deliver Fix issue #42.' });
    expect(byAgent.get('Gemini CLI')).toMatchObject({ style: 'name', hint: expect.stringMatching(/deliver skill by name/) });
    for (const row of repo.readme.invocation) {
      expect(readme).toContain(row.cell);
    }
  });

  test('the test command on the Trust page is the one in the contributing guide, without its comment', () => {
    expect(guideCommands('Run the checks')).toContain('python3 -m unittest discover -s tests -v');
    expect(guideCommands('Run the checks').filter((line) => line.includes('#'))).toEqual([]);
  });

  test('a sentence the contributing guide no longer has stops the build, naming the guide', () => {
    expect(guideSentences('Run the tests from the repository root.')).toBe('Run the tests from the repository root.');
    expect(() => guideSentences('No contributing guide says this')).toThrow(/^CONTRIBUTING\.md should have one sentence/);
    expect(() => guideCommands('No such heading')).toThrow(/^CONTRIBUTING\.md has no "No such heading" section/);
  });

  test("every README example starts with its skill's name", () => {
    for (const skill of repo.skills) {
      expect(skill.readme.example.split(' ')[0], skill.name).toBe(skill.name);
    }
  });
});

describe("the website's README", () => {
  const text = readFileSync('README.md', 'utf8');
  const scripts = Object.keys((JSON.parse(readFileSync('package.json', 'utf8')) as { scripts: Record<string, string> }).scripts);

  test('says how to run every npm script', () => {
    const missing = scripts.filter((name) => !text.includes(name === 'test' ? '`npm test`' : `npm run ${name}`));
    expect(missing).toEqual([]);
  });

  test('documents no command that package.json lacks', () => {
    const documented = [...text.matchAll(/`npm (?:run ([\w:-]+)|(test))\b/g)].map((m) => m[1] ?? m[2]);
    expect(documented.filter((name) => name !== undefined && !scripts.includes(name))).toEqual([]);
  });
});
