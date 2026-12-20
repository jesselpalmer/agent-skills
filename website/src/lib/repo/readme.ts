import { codeBlocks, codeSpans, findTable, parseTables, type Table } from './tables.ts';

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

export type InvocationStyle = 'slash' | 'dollar' | 'name';

export interface InvocationRow {
  agents: string[];
  style: InvocationStyle;
  /** The README's sample for this row, such as "/deliver Fix issue #42." */
  sample: string;
  /** Markdown of the whole cell, which can include a lead-in such as "Ask by name:". */
  cell: string;
}

export interface FolderRow {
  agents: string;
  folder: string;
  when: string;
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
  folders: FolderRow[];
  compatibility: CompatibilityRow[];
  /** Every line of every ```sh block, for checking that commands on the site exist in the README. */
  shellLines: string[];
}

const SKILL_TABLE = ['Start with', 'Example', 'Also installs'];
const INVOCATION_TABLE = ['Agent', 'How to run a skill'];
const FOLDER_TABLE = ['Agent', 'Skills folder', 'When the installer links there'];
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

function invocationRows(table: Table): InvocationRow[] {
  return table.rows.map(([agents = '', cell = '']) => {
    const sample = first(cell, `how ${agents} runs a skill`);
    const style: InvocationStyle = sample.startsWith('/') ? 'slash' : sample.startsWith('$') ? 'dollar' : 'name';
    return { agents: agents.split(',').map((agent) => agent.trim()), style, sample, cell };
  });
}

function folderRows(table: Table): FolderRow[] {
  return table.rows.map(([agents = '', folder = '', when = '']) => ({ agents, folder, when }));
}

function splitVersion(agent: string): { name: string; version: string | null } {
  const match = /^(.*?)\s+v?(\d+(?:\.\d+)+)$/.exec(agent);
  return match ? { name: match[1] ?? agent, version: match[2] ?? null } : { name: agent, version: null };
}

/**
 * A check is verified when the skills appeared and a read-only skill actually ran, partial when
 * only the skills appeared, and unchecked otherwise. The README's wording decides, not this site.
 */
export function checkStatus(skillsAppear: string, readOnlyRun: string): CheckStatus {
  const appeared = /^All\b/i.test(skillsAppear.trim());
  if (!appeared) return 'unchecked';
  return codeSpans(readOnlyRun).length > 0 ? 'verified' : 'partial';
}

function compatibilityRows(table: Table): CompatibilityRow[] {
  return table.rows.map(([agent = '', skillsAppear = '', readOnlyRun = '', subagentTool = '', checked = '']) => ({
    agent,
    ...splitVersion(agent),
    skillsAppear,
    readOnlyRun,
    subagentTool,
    checked: /^\d{4}-\d{2}-\d{2}$/.test(checked) ? checked : null,
    status: checkStatus(skillsAppear, readOnlyRun),
  }));
}

export function parseReadme(markdown: string): Readme {
  const tables = parseTables(markdown);
  return {
    skills: skillRows(findTable(tables, SKILL_TABLE, 'README.md')),
    invocation: invocationRows(findTable(tables, INVOCATION_TABLE, 'README.md')),
    folders: folderRows(findTable(tables, FOLDER_TABLE, 'README.md')),
    compatibility: compatibilityRows(findTable(tables, COMPATIBILITY_TABLE, 'README.md')),
    shellLines: codeBlocks(markdown)
      .filter((block) => block.lang === 'sh')
      .flatMap((block) => block.code.split('\n'))
      .map((line) => line.trim())
      .filter((line) => line !== ''),
  };
}

/**
 * The Markdown under one heading, up to the next heading of the same or a higher level. The site
 * shows some README sections word for word, so they cannot drift from the README.
 */
export function readmeSection(markdown: string, heading: string, options: { subsections?: boolean } = {}): string {
  const { subsections = true } = options;
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  let depth = 0;
  let start = -1;
  let fenced = false;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] ?? '';
    if (/^(```|~~~)/.test(line.trim())) fenced = !fenced;
    if (fenced) continue;
    const match = /^(#{1,6})\s+(.+?)\s*$/.exec(line);
    if (match === null) continue;
    const level = match[1]?.length ?? 0;
    if (start === -1) {
      if (match[2] === heading) {
        depth = level;
        start = i + 1;
      }
    } else if (level <= depth || !subsections) {
      return lines.slice(start, i).join('\n').trim();
    }
  }
  if (start === -1) {
    throw new Error(`README.md has no "${heading}" section. The website shows it, so keep the heading or update the site.`);
  }
  return lines.slice(start).join('\n').trim();
}

/** Blocks of Markdown separated by blank lines, keeping fenced code blocks whole. */
function blocks(markdown: string): string[] {
  const result: string[] = [];
  let current: string[] = [];
  let fenced = false;
  for (const line of markdown.replace(/\r\n/g, '\n').split('\n')) {
    if (/^\s*(```|~~~)/.test(line)) fenced = !fenced;
    if (!fenced && line.trim() === '') {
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
 * The one paragraph of the README that starts with the given words. The site quotes a few
 * README paragraphs where they fit; if one is reworded, the build stops instead of showing
 * stale text.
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

/** The list item of a README section whose bold lead is the given text, such as **Linked to this checkout.** */
export function readmeListItem(section: string, lead: string): string {
  const items = section.split(/\n(?=- )/).filter((item) => item.startsWith(`- **${lead}**`));
  if (items.length !== 1) {
    throw new Error(`README.md has ${items.length} list items starting "**${lead}**", and the website quotes exactly one.`);
  }
  return (items[0] as string).replace(/^- /, '').trim();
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
