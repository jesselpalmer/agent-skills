import { codeSpans, fenceTracker, findTable, parseTables, type Table } from './tables.ts';
import type { Syntax } from '../head-script.ts';

/** The README's own tables are the source of truth for examples, agents and compatibility. */
export interface ReadmeSkillRow {
  name: string;
  /** The README's example, such as "ci Diagnose the failures on PR #42." */
  example: string;
  /** The example without the leading skill name, or "" for a bare run. */
  exampleArgs: string;
  /** Skills listed under "Also installs", in README order. */
  alsoInstalls: string[];
}

/** How an agent calls a skill, in the README's table: the site's own example forms. */
export type InvocationStyle = Syntax;

export interface InvocationRow {
  agents: string[];
  style: InvocationStyle;
  /** The README's sample for this row, such as "/deliver Fix issue #42." */
  sample: string;
  /** Markdown of the whole cell, which can include a lead-in such as "Ask by name:". */
  cell: string;
}

export type CheckStatus = 'verified' | 'partial' | 'unchecked';

export interface CompatibilityRow {
  /** The agent with its version, as checked, such as "Codex CLI 0.162.1". */
  agent: string;
  name: string;
  version: string | null;
  skillsAppear: string;
  readOnlyRun: string;
  subagentTool: string;
  checked: string | null;
  status: CheckStatus;
}

export interface Readme {
  skills: ReadmeSkillRow[];
  invocation: InvocationRow[];
  compatibility: CompatibilityRow[];
}

const SKILL_TABLE = ['Start with', 'Example', 'Also installs'];
const INVOCATION_TABLE = ['Agent', 'How to run a skill'];
const COMPATIBILITY_TABLE = ['Agent', 'Skills appear', 'Read-only skill runs', 'Subagent tool', 'Checked'];

function first(cell: string, what: string): string {
  const span = codeSpans(cell)[0];
  if (span === undefined) throw new Error(`README: expected a code span for ${what} in "${cell}".`);
  return span;
}

function skillRows(table: Table): ReadmeSkillRow[] {
  return table.rows.map(([start = '', example = '', installs = '']) => {
    const name = first(start, 'the skill name');
    const sample = first(example, `the ${name} example`);
    if (sample !== name && !sample.startsWith(`${name} `)) {
      throw new Error(`README: the example for ${name} should start with the skill name: "${sample}".`);
    }
    return {
      name,
      example: sample,
      exampleArgs: sample.slice(name.length).trim(),
      alsoInstalls: installs.trim() === 'Nothing' ? [] : codeSpans(installs),
    };
  });
}

/** A cell starts with a `/command`, a `$command`, or "Ask by name:" and a sample request. */
function invocationStyle(cell: string, agents: string): InvocationStyle {
  const text = cell.trim();
  if (text.startsWith('`/')) return 'slash';
  if (text.startsWith('`$')) return 'dollar';
  if (text.startsWith('Ask by name:')) return 'name';
  throw new Error(
    `README: the way ${agents} runs a skill should start with a /command, a $command or "Ask by name:", not "${cell}". ` +
      'Skill pages build their instructions from it, so update website/src/lib/repo/readme.ts for a new style.',
  );
}

function invocationRows(table: Table): InvocationRow[] {
  return table.rows.map(([agents = '', cell = '']) => ({
    agents: agents.split(',').map((agent) => agent.trim()),
    style: invocationStyle(cell, agents),
    sample: first(cell, `how ${agents} runs a skill`),
    cell,
  }));
}

function splitVersion(agent: string): { name: string; version: string | null } {
  const match = /^(.*?)\s+v?(\d+(?:\.\d+)+)$/.exec(agent);
  return match ? { name: match[1] ?? agent, version: match[2] ?? null } : { name: agent, version: null };
}

const APPEARED = /^All \d+$/;
const NOT_CHECKED = 'Not yet checked';
/** One or more skill names, each as code, such as `prune`. */
const RAN = /^`[a-z0-9-]+`(?:,\s*`[a-z0-9-]+`)*$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * A check is verified when the skills appeared ("All 17") and the read-only run cell names the
 * skills that ran, partial when the skills appeared but no run completed, and unchecked when the
 * row says "Not yet checked". The README's wording decides; anything else stops the build rather
 * than being guessed at.
 */
export function checkStatus(skillsAppear: string, readOnlyRun: string): CheckStatus {
  const appear = skillsAppear.trim();
  if (appear === NOT_CHECKED) return 'unchecked';
  if (!APPEARED.test(appear)) {
    throw new Error(`README compatibility table: "Skills appear" should be "All <number>" or "${NOT_CHECKED}", not "${skillsAppear}".`);
  }
  return RAN.test(readOnlyRun.trim()) ? 'verified' : 'partial';
}

function checkedDate(cell: string, agent: string): string | null {
  const text = cell.trim();
  if (text === '') return null;
  if (!DATE.test(text)) throw new Error(`README compatibility table: "Checked" for ${agent} should be a date like 2026-12-14 or empty, not "${cell}".`);
  return text;
}

function compatibilityRows(table: Table): CompatibilityRow[] {
  return table.rows.map(([agent = '', skillsAppear = '', readOnlyRun = '', subagentTool = '', checked = '']) => ({
    agent,
    ...splitVersion(agent),
    skillsAppear,
    readOnlyRun,
    subagentTool,
    checked: checkedDate(checked, agent),
    status: checkStatus(skillsAppear, readOnlyRun),
  }));
}

export function parseReadme(markdown: string): Readme {
  const tables = parseTables(markdown);
  return {
    skills: skillRows(findTable(tables, SKILL_TABLE, 'README.md')),
    invocation: invocationRows(findTable(tables, INVOCATION_TABLE, 'README.md')),
    compatibility: compatibilityRows(findTable(tables, COMPATIBILITY_TABLE, 'README.md')),
  };
}

/**
 * The Markdown under one heading, up to the next heading of the same or a higher level. The site
 * shows some README sections word for word, so they cannot drift from the README.
 */
export function readmeSection(markdown: string, heading: string, options: { subsections?: boolean; file?: string } = {}): string {
  const { subsections = true, file = 'README.md' } = options;
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  let depth = 0;
  let start = -1;
  let end = lines.length;
  const fenced = fenceTracker();
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] ?? '';
    if (fenced(line)) continue;
    const match = /^(#{1,6})\s+(.+?)\s*$/.exec(line);
    if (match === null) continue;
    const level = match[1]?.length ?? 0;
    if (start === -1) {
      if (match[2] === heading) {
        depth = level;
        start = i + 1;
      }
    } else if (level <= depth || !subsections) {
      end = i;
      break;
    }
  }
  if (start === -1) {
    throw new Error(`${file} has no "${heading}" section. The website shows it, so keep the heading or update the site.`);
  }
  const section = lines.slice(start, end).join('\n').trim();
  if (section === '') throw new Error(`${file}'s "${heading}" section has no text of its own for the website to show.`);
  return section;
}

/** Blocks of Markdown separated by blank lines, keeping fenced code blocks whole. */
function blocks(markdown: string): string[] {
  const result: string[] = [];
  let current: string[] = [];
  const fenced = fenceTracker();
  for (const line of markdown.replace(/\r\n/g, '\n').split('\n')) {
    if (!fenced(line) && line.trim() === '') {
      if (current.length > 0) result.push(current.join('\n'));
      current = [];
    } else {
      current.push(line);
    }
  }
  if (current.length > 0) result.push(current.join('\n'));
  return result;
}

/**
 * The one paragraph of the README that starts with the given words. The site shows the
 * paragraph's current text; the build stops only when no paragraph, or more than one, starts
 * with these words.
 */
export function readmeParagraph(markdown: string, start: string): string {
  const found = blocks(markdown).filter((block) => block.startsWith(start));
  if (found.length !== 1) {
    throw new Error(
      `README.md has ${found.length} paragraphs starting "${start}", and the website quotes exactly one. Update the site to match the README.`,
    );
  }
  return found[0] as string;
}

/**
 * A README section without the paragraphs that open with these words, for a page that shows them
 * in another place. Each must be there exactly once, so a reworded paragraph stops the build
 * instead of showing up twice.
 */
export function withoutParagraphs(section: string, starts: readonly string[]): string {
  const all = blocks(section);
  for (const start of starts) {
    const count = all.filter((block) => block.startsWith(start)).length;
    if (count !== 1) {
      throw new Error(
        `README.md has ${count} paragraphs starting "${start}" in this section, and the website leaves out exactly one. Update the site to match the README.`,
      );
    }
  }
  return all.filter((block) => !starts.some((start) => block.startsWith(start))).join('\n\n');
}

/**
 * The list item of a README section whose bold lead is the given text, such as
 * **Linked to this checkout.** An item ends at the next item or at the first line after a blank
 * line that isn't indented, so a paragraph after the list is never pulled in.
 */
export function readmeListItem(section: string, lead: string): string {
  const lines = section.split('\n');
  const start = lines.findIndex((line) => line.startsWith(`- **${lead}**`));
  const others = lines.filter((line) => line.startsWith(`- **${lead}**`)).length;
  if (start === -1 || others !== 1) {
    throw new Error(`README.md has ${others} list items starting "**${lead}**", and the website quotes exactly one.`);
  }
  let end = start + 1;
  for (; end < lines.length; end++) {
    const line = lines[end] ?? '';
    if (line.startsWith('- ')) break;
    if (line.trim() !== '' && !/^\s/.test(line) && (lines[end - 1] ?? '').trim() === '') break;
  }
  return lines.slice(start, end).join('\n').replace(/^- /, '').trim();
}

/** A README section split around its first table, so the site can show its own version of the table. */
export function splitAtTable(section: string): { before: string; after: string } {
  const lines = section.split('\n');
  const start = lines.findIndex((line) => line.startsWith('|'));
  if (start === -1) throw new Error('Expected a table in this README section.');
  let end = start;
  while (end < lines.length && (lines[end] ?? '').startsWith('|')) end++;
  return { before: lines.slice(0, start).join('\n').trim(), after: lines.slice(end).join('\n').trim() };
}
