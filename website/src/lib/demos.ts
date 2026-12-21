import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { parseDataYaml } from './yaml-data.ts';
import { z } from 'astro/zod';
import { reportProblems } from './problems.ts';
import { normalize } from './repo/catalog.ts';
import { exists } from './repo/files.ts';
import { repositoryVersion } from './repo/version.ts';
import { NUMBER_WORDS } from './text.ts';

/**
 * Recorded skill runs. The files in src/data/demos/ are the recording, unchanged; demos.yaml says
 * which runs the site shows, sums up each result, names the steps the home page lists, and gives
 * the caveats each run needs. Every one of those is checked against the recording (see
 * checkAgainst below and the comment at the top of demos.yaml).
 */

const step = z.strictObject({
  n: z.number().int().positive(),
  summary: z.string().min(1),
  command: z.string().optional(),
  excerpt: z.string().optional(),
  excerpt_source: z.string().optional(),
  note: z.string().optional(),
  role: z.enum(['lead', 'reviewer']).optional(),
  perspective: z.string().optional(),
  verdict: z.string().optional(),
});

/** What to know about a recording: a short title, the site's sentence, and the README words behind it. */
const caveat = z.strictObject({ title: z.string().min(1), text: z.string().min(1), quote: z.string().min(1) });

/** One item of a list in a result card: Markdown, or Markdown with where it is and a line under it. */
const item = z.union([
  z.string().min(1),
  z.strictObject({ text: z.string().min(1), where: z.string().min(1).optional(), note: z.string().min(1).optional() }),
]);

/** One row of a result card: a sentence with an optional quieter one after it, paragraphs, or a list. */
const fact = z.union([
  z.strictObject({ label: z.string().min(1), text: z.string().min(1), note: z.string().min(1).optional() }),
  z.strictObject({ label: z.string().min(1), paragraphs: z.array(z.string().min(1)).min(1) }),
  z.strictObject({ label: z.string().min(1), items: z.array(item).min(1), after: z.string().min(1).optional() }),
]);

const pickedStep = z.strictObject({
  n: z.number().int().positive(),
  /** What the step did, in a few words. */
  name: z.string().min(1),
  /** What it established, in one line. */
  found: z.string().min(1),
  /**
   * Which lines of the step's output the home page shows, as [from, to] ranges counted from 1.
   * Needed when the output is longer than HOME_LINES; leave it out to show all of a short one.
   */
  lines: z.array(z.tuple([z.number().int().positive(), z.number().int().positive()])).min(1).optional(),
});

const config = z.strictObject({
  recording: z.strictObject({
    model: z.string(),
    date: z.iso.date(),
    commit: z.string().regex(/^[0-9a-f]{40}$/),
    /** Shown as "It ran on Linux only." The recording's README must say "**Linux only.**". */
    platform: z.string(),
  }),
  demos: z.array(
    z.strictObject({
      id: z.string().regex(/^[a-z-]+$/),
      folder: z.string(),
      skill: z.string(),
      /** The reader's question the run answers. Its tab and heading show it after the skill's name; its own page leads with it. */
      question: z.string().min(1),
      /** A short name for the run, for the list of runs in llms.txt. */
      title: z.string(),
      prompt: z.string(),
      /** What the run was pointed at. */
      where: z.string().min(1),
      /** What the run touched, in one line. */
      touched: z.string().min(1),
      /** Who ran it and where, in one line, from the recording's README. */
      setup: z.string().min(1),
      result: z.strictObject({
        headline: z.string().min(1),
        summary: z.string().min(1),
        facts: z.array(fact).min(1),
      }),
      steps: z.array(pickedStep).min(1),
      caveats: z.array(caveat),
    }),
  ),
});

export type DemoStep = z.infer<typeof step>;
export type ResultFact = z.infer<typeof fact>;
export type ResultItem = z.infer<typeof item>;

/** A step the home page lists: the recorded step, with a short name and what it found. */
export interface PickedStep {
  readonly name: string;
  readonly found: string;
  readonly step: DemoStep;
  /** The step's command as the home page shows it, cut with "…" when long (commandExcerpt). */
  readonly command: string | null;
  /** The lines of its output the home page shows, with "…" where lines are left out (outputExcerpt). */
  readonly excerpt: readonly string[] | null;
}

/** What was typed to start a run: the agent's prefix, the skill and the rest of the prompt. */
export interface TypedPrompt {
  /** The prefix as typed: "/" for most agents, "$" for Codex. */
  readonly prefix: '/' | '$';
  readonly skill: string;
  readonly text: string;
}
export type Recording = z.infer<typeof config>['recording'];
export type DemoConfig = z.infer<typeof config>;

export interface Demo {
  readonly id: string;
  readonly skill: string;
  readonly question: string;
  readonly title: string;
  /** The prompt as the person typed it, with the agent's prefix. */
  readonly prompt: string;
  /** The same prompt in its parts, so a page shows it exactly as it was typed. */
  readonly typed: TypedPrompt;
  readonly where: string;
  readonly touched: string;
  readonly setup: string;
  readonly result: {
    readonly headline: string;
    readonly summary: string;
    readonly facts: readonly ResultFact[];
  };
  /** Every recorded step, in order. */
  readonly steps: readonly DemoStep[];
  /** The steps the home page lists, in run order. */
  readonly picked: readonly PickedStep[];
  /** The report the agent showed, as Markdown. */
  readonly report: string;
  readonly caveats: readonly z.infer<typeof caveat>[];
  /** Stretches of the log the recording's README says something about, such as entries written afterwards. */
  readonly spans: readonly LogSpan[];
  /** Repository paths of the recording's files, for links to the raw record. */
  readonly files: readonly string[];
  readonly folder: string;
}

/** A stretch of a run's log, with what the recording's README says about it. */
export interface LogSpan {
  readonly from: number;
  readonly to: number;
  readonly label: string;
  readonly text: string;
}

/**
 * What no recorded run holds, said on every run page and under the runs on the home page. The run
 * pages stop the build if a run of a skill that can push and merge is added (runs/[id].astro).
 */
export const NOT_RECORDED =
  'No figures for the agents’ own time or token use were recorded, and no run of a skill that pushes or merges has been recorded yet.';

/** The most lines of a step's output the home page shows. Each run's own page shows all of them. */
export const HOME_LINES = 12;

/** About how many characters of a step's command the home page shows. */
export const HOME_COMMAND = 160;

/** Marks where the home page leaves part of a recorded command or output out. */
export const CUT = '…';

/**
 * A step's output as the home page shows it: the lines `ranges` names (from demos.yaml, counted
 * from 1), or all of them, with a line of "…" wherever lines are left out. Ranges outside the
 * output, out of order or overlapping, or more lines than HOME_LINES, are problems.
 */
export function outputExcerpt(
  output: string,
  ranges: readonly (readonly [number, number])[] | undefined,
  where: string,
): { lines: string[]; problems: string[] } {
  const all = output.replace(/\n$/, '').split('\n');
  if (ranges === undefined) {
    if (all.length <= HOME_LINES) return { lines: all, problems: [] };
    return { lines: [], problems: [`${where}: the output has ${all.length} lines, more than the ${HOME_LINES} the home page shows. Name the ones to show with lines: [[from, to]].`] };
  }
  const problems: string[] = [];
  const lines: string[] = [];
  let last = 0;
  for (const [from, to] of ranges) {
    if (to > all.length) {
      problems.push(`${where}: lines ${from} to ${to} run past the end of the output, which has ${all.length} lines.`);
      continue;
    }
    if (from > to || from <= last) {
      problems.push(`${where}: lines ${from} to ${to} are not in order within the output's ${all.length} lines.`);
      continue;
    }
    if (from > last + 1) lines.push(CUT);
    lines.push(...all.slice(from - 1, to));
    last = to;
  }
  if (last < all.length) lines.push(CUT);
  const shown = lines.filter((line) => line !== CUT).length;
  if (shown > HOME_LINES) problems.push(`${where}: lines names ${shown} lines of output, more than the ${HOME_LINES} the home page shows.`);
  return { lines, problems };
}

/**
 * A step's command as the home page shows it: whole when it is short, otherwise its first three
 * lines, cut after the last whole statement (after a ; or an &&) or the last word within about
 * HOME_COMMAND characters, with "…" after it.
 */
export function commandExcerpt(command: string): string {
  const lines = command.split('\n');
  const kept = lines.slice(0, 3).join('\n');
  if (kept.length <= HOME_COMMAND) return lines.length > 3 ? `${kept}\n${CUT}` : command;
  const head = kept.slice(0, HOME_COMMAND);
  const statement = Math.max(head.lastIndexOf('; ') + 1, head.lastIndexOf(' && ') + 3);
  const word = head.lastIndexOf(' ');
  const end = statement > HOME_COMMAND / 3 ? statement : word > 0 ? word : HOME_COMMAND;
  return `${kept.slice(0, end).trimEnd()} ${CUT}`;
}

/** The parts of a prompt as typed, such as "/ci Diagnose …" or "$ci Diagnose …". */
export function typedPrompt(prompt: string): TypedPrompt | null {
  const match = /^([/$])([a-z][\w-]*)(?:\s+([\s\S]*))?$/.exec(prompt);
  if (match === null) return null;
  return { prefix: match[1] === '$' ? '$' : '/', skill: match[2] ?? '', text: match[3] ?? '' };
}

/** The heading of the recordings' README over the notes the site must show, one bullet each. */
export const CAVEATS_HEADING = 'Caveats to keep visible on the site';

/**
 * The notes under CAVEATS_HEADING in the recordings' README, one per bullet (-, * or +). A bullet's
 * wrapped lines, and lines set in under it, are joined to it with a space. Text after a blank line
 * that is not set in, and a smaller heading, belong to no note. The section ends at the next
 * heading of its level or above. Null when the README has no such section.
 */
export function caveatNotes(readmeText: string): string[] | null {
  const lines = readmeText.split(/\r?\n/);
  const start = lines.findIndex((line) => line.trimEnd() === `## ${CAVEATS_HEADING}`);
  if (start === -1) return null;
  const notes: string[] = [];
  // Whether the next line can continue the last note, and whether a blank line came before it.
  let open = false;
  let blank = false;
  for (const line of lines.slice(start + 1)) {
    const heading = /^(#{1,6})(?:[ \t]|$)/.exec(line);
    if (heading !== null) {
      if ((heading[1] ?? '').length <= 2) break;
      open = false;
    } else if (line.trim() === '') {
      blank = true;
      continue;
    } else {
      const bullet = /^[-*+][ \t]+(.*)$/.exec(line);
      if (bullet !== null) {
        notes.push((bullet[1] ?? '').trim());
        open = true;
      } else {
        if (blank && !/^[ \t]/.test(line)) open = false;
        if (open) notes[notes.length - 1] += ` ${line.trim()}`;
      }
    }
    blank = false;
  }
  return notes;
}

/** A range of log entries that a note or a caveat names: its numbers, and its words as written. */
interface EntryRange {
  readonly from: number;
  readonly to: number;
  readonly written: string;
}

/** The ranges of log entries a text names, such as "entries 3 to 5", "Entries 3-5" or "entry 3 through 5". */
function entryRanges(text: string): EntryRange[] {
  return [...text.matchAll(/\bentr(?:y|ies)\s+(\d+)\s*(?:to|through|[-\u2013\u2014])\s*(\d+)\b/gi)].map((m) => ({ from: Number(m[1]), to: Number(m[2]), written: m[0] }));
}

/** A note under CAVEATS_HEADING split at its head: "**ci.** Some words." is about ci, and its body is "Some words.". */
function noteHead(note: string): { readonly folder: string; readonly body: string } | undefined {
  const head = /^\*\*(.+?)\.\*\*(?:\s+|$)/.exec(note);
  return head === null ? undefined : { folder: head[1] ?? '', body: note.slice(head[0].length) };
}

/**
 * The stretches of a log that the recording's README describes in its note on that folder (the
 * bullet under CAVEATS_HEADING that starts with **<folder>.**): entries written from the session
 * record afterwards, and entries that re-check numbers. Found by the README's words, so a changed
 * note never shows a wrong label: a range it names in words the site does not read is a problem,
 * and so is a caveat that names a range the log does not mark (loadDemos).
 */
export function logSpans(readmeText: string, folder: string, steps: number): { spans: LogSpan[]; problems: string[] } {
  const note = (caveatNotes(readmeText) ?? []).map(noteHead).find((head) => head?.folder === folder)?.body ?? '';
  const spans: LogSpan[] = [];
  const afterwards = /entries (\d+) to (\d+) of its log were written from its session record after they ran/.exec(note);
  if (afterwards !== null) {
    spans.push({ from: Number(afterwards[1]), to: Number(afterwards[2]), label: 'Written down afterwards', text: 'The agent wrote these entries from its session record after they had run. They could not be compared with a recording.' });
  }
  const rechecks = /Entries (\d+) to (\d+) re-check the numbers against saved files/.exec(note);
  if (rechecks !== null) {
    spans.push({ from: Number(rechecks[1]), to: Number(rechecks[2]), label: 'Re-checks', text: 'These entries re-check the numbers against files the run saved.' });
  }
  spans.sort((a, b) => a.from - b.from);
  // A range named in a sentence the site does not read would otherwise go unmarked, with no warning.
  const unread = entryRanges(note).filter((range) => !spans.some((span) => span.from === range.from && span.to === range.to));
  const problems = unread.map((range) => `src/data/demos/README.md: the note on ${folder} names entries ${range.from} to ${range.to} in words the site does not read, so they would not be marked.`);
  problems.push(...spans.flatMap((span, i) => {
    const before = spans[i - 1];
    if (span.from < 1 || span.to > steps || span.from > span.to) return [`src/data/demos/README.md: ${folder} entries ${span.from} to ${span.to} are not steps of the log, which has ${steps}.`];
    if (before !== undefined && span.from <= before.to) return [`src/data/demos/README.md: ${folder} entries ${before.from} to ${before.to} and ${span.from} to ${span.to} overlap.`];
    return [];
  }));
  return { spans, problems };
}

/** One piece of a long log entry: words, or a command the entry ran between ~~~~ fences. */
export interface EntryPiece {
  readonly kind: 'text' | 'sh';
  readonly text: string;
}

/** An entry longer than this is cut after its first sentence in the row of the log. */
const LONG_ENTRY = 320;

/**
 * A log entry as what its row shows and the rest. A short entry with no commands in it is shown
 * whole. A longer one, or one with commands between ~~~~ fences, shows its first sentence; the
 * rest follows in order when the step is opened. Nothing is reworded and nothing is dropped.
 */
export function splitEntry(summary: string): { head: string; rest: EntryPiece[] } {
  if (!summary.includes('~~~~') && summary.length <= LONG_ENTRY) return { head: summary, rest: [] };
  const pieces: EntryPiece[] = [];
  const fence = /\s*~~~~(\w*) (.*?) ~~~~\s*/g;
  let at = 0;
  for (const match of summary.matchAll(fence)) {
    const before = summary.slice(at, match.index).trim();
    if (before !== '') pieces.push({ kind: 'text', text: before });
    pieces.push({ kind: 'sh', text: match[2] ?? '' });
    at = match.index + match[0].length;
  }
  const last = summary.slice(at).trim();
  if (last !== '') pieces.push({ kind: 'text', text: last });
  const first = pieces.findIndex((piece) => piece.kind === 'text');
  const words = pieces[first]?.text;
  if (words === undefined) return { head: summary, rest: [] };
  const end = /(?<=[.!?])\s+(?=[A-Z`"“(])/.exec(words);
  const list = /:\s+-\s/.exec(words);
  const cut = list !== null && (end === null || list.index < end.index) ? { head: list.index + 1, tail: list.index + 1 } : end !== null ? { head: end.index, tail: end.index + end[0].length } : null;
  const head = cut === null ? words : words.slice(0, cut.head);
  const tail = cut === null ? '' : words.slice(cut.tail).trim();
  const rest = [...pieces.slice(0, first), ...(tail !== '' ? [{ kind: 'text' as const, text: tail }] : []), ...pieces.slice(first + 1)];
  return rest.length === 0 ? { head: summary, rest: [] } : { head, rest };
}

/**
 * How many of a run's steps show output, by where it came from, for the line that says so. Every
 * label outputLabel gives counts as one of these kinds; a new kind stops the build.
 */
export function outputKinds(steps: readonly DemoStep[]): { total: number; replayed: number; saved: number; lead: number; skillFile: number } {
  const labels = steps.filter((s) => s.excerpt !== undefined).map(outputLabel);
  const count = (test: (label: string) => boolean) => labels.filter(test).length;
  const kinds = {
    total: labels.length,
    replayed: count((l) => l.startsWith('Replayed afterwards')),
    saved: count((l) => l.endsWith(', saved by the run')),
    lead: count((l) => l === 'From the lead’s log'),
    skillFile: count((l) => l.startsWith('From skills/')),
  };
  if (kinds.replayed + kinds.saved + kinds.lead + kinds.skillFile !== kinds.total) {
    throw new Error(`A recorded step's output has a label the run pages can't count: ${labels.join(', ')}`);
  }
  return kinds;
}

export interface Demos {
  readonly recording: Recording;
  readonly demos: readonly Demo[];
  readonly problems: readonly string[];
}

const DEMO_FOLDER = path.join('src', 'data', 'demos');
const RECORD_FILES = [
  'steps.json',
  'report.md',
  'actions.md',
  'lead-notes.md',
  'reviewer-1-general.md',
  'reviewer-2-boundary.md',
  'reviewer-3-failures.md',
];

function parseFile<T>(schema: z.ZodType<T>, data: unknown, file: string): T {
  const result = schema.safeParse(data);
  if (!result.success) {
    const issues = result.error.issues.map((issue) => `  ${issue.path.join('.')}: ${issue.message}`).join('\n');
    throw new Error(`${file} does not match its schema:\n${issues}`);
  }
  return result.data;
}

/** Markdown as a reader sees it: no emphasis markers, code ticks or link targets, whitespace collapsed. */
export function plainText(markdown: string): string {
  return normalize(
    markdown
      .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
      .replace(/`+/g, '')
      .replace(/\*\*|__/g, ''),
  );
}

/**
 * Numbers in a line of text, such as 82, 3.9.6, 08:17, 15,450 and nine. Digits inside a word, such
 * as the 16 in a commit hash like 16f37ab, don't count.
 */
export function numbersIn(text: string): string[] {
  return [...text.matchAll(NUMBER)].map((match) => match[0]);
}

/**
 * Whole numbers in digits, and the words zero to twelve that the site writes small numbers as. A
 * word after a hyphen is the end of a larger number, such as eighty-two, and doesn't count.
 */
const NUMBER = new RegExp(String.raw`(?<![\w.,])\d+(?:[.,:]\d+)*(?![\w])|(?<![\w-])(?:${NUMBER_WORDS.join('|')})\b`, 'gi');

/** What a number found by numbersIn stands for: digits as written, a word as its digits. */
function valueOf(number: string): string {
  const word = NUMBER_WORDS.indexOf(number.toLowerCase());
  return word === -1 ? number : String(word);
}

/**
 * Problems with a line the site writes about a recording. The line passes if the source says it
 * word for word; otherwise every number in it, in digits or words, must appear in the source in
 * either form, so a summary can't invent or change a figure.
 */
export function checkAgainst(line: string, source: string, where: string): string[] {
  const text = plainText(source);
  if (text.includes(plainText(line))) return [];
  // Whole numbers only: 69 is not in a source that says 696.
  const known = new Set(numbersIn(text).map(valueOf));
  return numbersIn(line)
    .filter((number) => !known.has(valueOf(number)))
    .map((number) => `${where}: "${line.slice(0, 80)}" says ${number}, which the recording doesn't.`);
}

/**
 * Where a step's output came from, as the label over it says: replayed afterwards from saved
 * files, quoted from a file the run saved, from the skill file, or from the lead's log.
 */
export function outputLabel(step: DemoStep): string {
  if (step.excerpt_source !== undefined) {
    return step.excerpt_source.startsWith('Replayed after the run') ? 'Replayed afterwards from files the run saved' : step.excerpt_source;
  }
  const saved = /^Full (?:report|record): ([\w.-]+\.md)\.$/.exec(step.note ?? '')?.[1];
  if (saved !== undefined) return `${saved}, saved by the run`;
  const skillFile = step.command === undefined ? /\((skills\/[\w-]+\/SKILL\.md)\b/.exec(step.summary)?.[1] : undefined;
  if (skillFile !== undefined) return `From ${skillFile}`;
  return step.role === 'lead' ? 'From the lead’s log' : 'Output';
}

/** Every line of text in a result row, for checking against the report. */
export function factLines(f: ResultFact): string[] {
  if ('paragraphs' in f) return [...f.paragraphs];
  if ('items' in f) {
    const items = f.items.flatMap((it) => (typeof it === 'string' ? [it] : [it.text, it.where, it.note].filter((x): x is string => x !== undefined)));
    return f.after === undefined ? items : [...items, f.after];
  }
  return f.note === undefined ? [f.text] : [f.text, f.note];
}

export function loadDemos(websiteRoot = process.cwd()): Demos {
  const folder = path.join(websiteRoot, DEMO_FOLDER);
  const configFile = path.join('src', 'data', 'demos.yaml');
  const data = parseFile(config, parseDataYaml(readFileSync(path.join(websiteRoot, configFile), 'utf8'), `website/${configFile}`), `website/${configFile}`);
  const rawReadme = readFileSync(path.join(folder, 'README.md'), 'utf8');
  const readme = normalize(rawReadme);
  const problems: string[] = [];
  const notes = caveatNotes(rawReadme);
  if (notes === null) problems.push(`src/data/demos/README.md has no section "${CAVEATS_HEADING}", which the caveats quote.`);
  // logSpans marks a run's log only from the first note headed with its folder. Ranges in a second
  // note on the same run, or in a note on no run, would go unmarked.
  const folders = data.demos.map((entry) => entry.folder);
  const headed = (notes ?? []).map((note) => ({ note, about: noteHead(note)?.folder }));
  for (const folder of new Set(folders)) {
    const count = headed.filter(({ about }) => about === folder).length;
    if (count > 1) problems.push(`src/data/demos/README.md has ${count} notes headed **${folder}.**, and the site reads only the first. Make them one note.`);
  }
  for (const { note, about } of headed) {
    if (about !== undefined && folders.includes(about)) continue;
    const which = about === undefined ? `a note under "${CAVEATS_HEADING}" with no **<folder>.** head` : `the note headed **${about}.**`;
    for (const range of entryRanges(note)) {
      problems.push(`src/data/demos/README.md: ${which} names ${range.written}, but the site marks entries only from the note headed with the folder of one of its runs (${folders.join(', ')}).`);
    }
  }
  if (!readme.includes(normalize(`**${data.recording.platform} only.**`))) {
    problems.push(`src/data/demos.yaml: src/data/demos/README.md doesn't say "**${data.recording.platform} only.**"`);
  }
  const ids = data.demos.map((entry) => entry.id);
  for (const id of new Set(ids)) {
    if (ids.filter((other) => other === id).length > 1) problems.push(`src/data/demos.yaml: more than one demo has the id ${id}`);
  }
  const demos = data.demos.map((entry): Demo => {
    const where = `src/data/demos.yaml (${entry.id})`;
    const dir = path.join(folder, entry.folder);
    const stepsFile = `website/${DEMO_FOLDER.split(path.sep).join('/')}/${entry.folder}/steps.json`;
    const steps = parseFile(z.array(step), JSON.parse(readFileSync(path.join(dir, 'steps.json'), 'utf8')), stepsFile);
    if (steps.some((s, i) => s.n !== i + 1)) problems.push(`${entry.folder}/steps.json: steps are not numbered 1 to ${steps.length} in order`);
    if (!/^[\w-]+$/.test(entry.skill) || !exists(path.join(websiteRoot, '..'), `skills/${entry.skill}/SKILL.md`)) {
      problems.push(`${where}: there is no skills/${entry.skill}/SKILL.md`);
    }
    // The home page lists the steps in order, so they must be distinct steps, in the run's order.
    if (entry.steps.some((picked, i) => i > 0 && picked.n <= (entry.steps[i - 1]?.n ?? 0))) {
      problems.push(`${where}: steps must be distinct step numbers in increasing order`);
    }
    const byNumber = new Map(steps.map((s) => [s.n, s]));
    const picked = entry.steps.flatMap((choice): PickedStep[] => {
      const recorded = byNumber.get(choice.n);
      if (recorded === undefined) {
        problems.push(`${where}: step ${choice.n} is not a step of ${entry.folder}`);
        return [];
      }
      const said = [recorded.summary, recorded.command, recorded.excerpt, recorded.perspective, recorded.verdict].filter(Boolean).join('\n');
      problems.push(...checkAgainst(choice.found, said, `${where} step ${choice.n}`));
      let excerpt: string[] | null = null;
      if (recorded.excerpt !== undefined) {
        const cut = outputExcerpt(recorded.excerpt, choice.lines, `${where} step ${choice.n}`);
        problems.push(...cut.problems);
        excerpt = cut.lines;
      } else if (choice.lines !== undefined) {
        problems.push(`${where} step ${choice.n}: names lines, but the step has no output.`);
      }
      const command = recorded.command === undefined ? null : commandExcerpt(recorded.command);
      return [{ name: choice.name, found: choice.found, step: recorded, command, excerpt }];
    });
    // A run of a skill starts with the skill's name after the agent's prefix, such as /ci or $ci.
    const typed = typedPrompt(entry.prompt);
    if (typed === null || typed.skill !== entry.skill) {
      problems.push(`${where}: the prompt should start with /${entry.skill} or $${entry.skill}, the skill this run is of`);
    }
    // The whole prompt, as a code span, so a prompt cut short still fails.
    if (!readme.includes(normalize(`\`${entry.prompt}\``))) {
      problems.push(`${where}: the prompt is not in src/data/demos/README.md as written there`);
    }
    const report = readFileSync(path.join(dir, 'report.md'), 'utf8');
    entry.caveats.forEach(({ title, text, quote }, i) => {
      // The note a caveat quotes is the one bullet under CAVEATS_HEADING that holds the quote.
      const holding = (notes ?? []).filter((note) => normalize(note).includes(normalize(quote)));
      if (holding.length === 0) problems.push(`${where} caveats[${i}]: caveat quote not found in any note under "${CAVEATS_HEADING}" in src/data/demos/README.md: "${quote}"`);
      if (holding.length > 1) problems.push(`${where} caveats[${i}]: caveat quote is in ${holding.length} notes under "${CAVEATS_HEADING}" in src/data/demos/README.md, so which one it quotes is unclear: "${quote}"`);
      // The caveat says it in the site's words, with no figure that its note and the run's report
      // don't give. Until its note is clear, every figure in the README counts.
      const source = `${holding.length === 1 ? holding[0] : rawReadme}\n${report}`;
      problems.push(...checkAgainst(title, source, `${where} caveats[${i}].title`));
      problems.push(...checkAgainst(text, source, `${where} caveats[${i}].text`));
    });
    const { headline, summary, facts } = entry.result;
    problems.push(...checkAgainst(headline, report, `${where} result.headline`));
    problems.push(...checkAgainst(summary, report, `${where} result.summary`));
    facts.forEach((f, i) => {
      for (const line of factLines(f)) problems.push(...checkAgainst(line, report, `${where} result.facts[${i}]`));
    });
    problems.push(...checkAgainst(entry.setup, readme, `${where} setup`));
    // The step count comes from the recording itself.
    problems.push(...checkAgainst(entry.touched, `${report}\n${steps.length} steps`, `${where} touched`));
    problems.push(...checkAgainst(entry.where, report, `${where} where`));
    const marked = logSpans(rawReadme, entry.folder, steps.length);
    problems.push(...marked.problems);
    // Each range of entries a caveat names must be a marked span. If one is not, the README's note
    // on this run is missing or names other entries.
    for (const { quote } of entry.caveats) {
      for (const { from, to } of entryRanges(quote)) {
        if (!marked.spans.some((span) => span.from === from && span.to === to)) {
          problems.push(`${where}: a caveat names entries ${from} to ${to}, which the log does not mark. Does src/data/demos/README.md still have its note headed **${entry.folder}.**?`);
        }
      }
    }
    const files = RECORD_FILES.filter((file) => existsSync(path.join(dir, file))).map(
      (file) => `website/${DEMO_FOLDER.split(path.sep).join('/')}/${entry.folder}/${file}`,
    );
    return {
      id: entry.id,
      skill: entry.skill,
      question: entry.question,
      title: entry.title,
      prompt: entry.prompt,
      typed: typed ?? { prefix: '/', skill: entry.skill, text: entry.prompt },
      where: entry.where,
      touched: entry.touched,
      setup: entry.setup,
      result: entry.result,
      steps,
      picked,
      report,
      caveats: entry.caveats,
      spans: marked.spans,
      files,
      folder: entry.folder,
    };
  });
  return { recording: data.recording, demos, problems };
}

/** The demo with this id. Throws rather than letting a page render without its run. */
export function demoById(demos: Demos, id: string): Demo {
  const demo = demos.demos.find((d) => d.id === id);
  if (demo === undefined) throw new Error(`No recorded run has the id "${id}". Restart the dev server if you just renamed one.`);
  return demo;
}

let cached: { demos: Demos; version: number } | undefined;

/**
 * The recorded runs, loaded once per build, and again in the dev server after a file the site
 * reads changes (repo/version.ts). Like the skill catalog, any problem stops the build.
 */
export function getDemos(): Demos {
  const version = repositoryVersion();
  if (cached !== undefined && cached.version === version) return cached.demos;
  const demos = loadDemos();
  reportProblems('The recorded demos disagree with demos.yaml', demos.problems);
  cached = { demos, version };
  return demos;
}
