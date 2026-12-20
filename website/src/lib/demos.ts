import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { parseDataYaml } from './yaml-data.ts';
import { z } from 'astro/zod';
import { reportProblems } from './problems.ts';
import { normalize } from './repo/catalog.ts';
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
      /** The question the run answers, used as its tab label. */
      question: z.string().min(1),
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

/** What no recorded run holds, said on every run page and under the runs on the home page. */
export const NOT_RECORDED = 'No time or token figures were recorded, and no run of a skill that pushes or merges has been recorded yet.';

/**
 * The stretches of a log that the recording's README describes in its note on that folder: entries
 * written from the session record afterwards, and entries that re-check numbers. Found by the
 * README's words, so a note that changes stops showing a label rather than showing a wrong one.
 */
export function logSpans(readmeText: string, folder: string, steps: number): { spans: LogSpan[]; problems: string[] } {
  const note = new RegExp(String.raw`^- \*\*${folder.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\.\*\* (.+)$`, 'm').exec(readmeText)?.[1] ?? '';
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
  const problems = spans.flatMap((span, i) => {
    const before = spans[i - 1];
    if (span.from < 1 || span.to > steps || span.from > span.to) return [`src/data/demos/README.md: ${folder} entries ${span.from} to ${span.to} are not steps of the log, which has ${steps}.`];
    if (before !== undefined && span.from <= before.to) return [`src/data/demos/README.md: ${folder} entries ${before.from} to ${before.to} and ${span.from} to ${span.to} overlap.`];
    return [];
  });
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
    if (!existsSync(path.join(websiteRoot, '..', 'skills', entry.skill, 'SKILL.md'))) {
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
      return [{ name: choice.name, found: choice.found, step: recorded }];
    });
    // A run of a skill starts with the skill's name after the agent's prefix, such as /ci or $ci.
    if (!new RegExp(`^[/$]${entry.skill}(?:\\s|$)`).test(entry.prompt)) {
      problems.push(`${where}: the prompt should start with /${entry.skill} or $${entry.skill}, the skill this run is of`);
    }
    // The whole prompt, as a code span, so a prompt cut short still fails.
    if (!readme.includes(normalize(`\`${entry.prompt}\``))) {
      problems.push(`${where}: the prompt is not in src/data/demos/README.md as written there`);
    }
    for (const { quote } of entry.caveats) {
      if (!readme.includes(normalize(quote))) problems.push(`${where}: caveat quote not found in src/data/demos/README.md: "${quote}"`);
    }
    const report = readFileSync(path.join(dir, 'report.md'), 'utf8');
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
    const files = RECORD_FILES.filter((file) => existsSync(path.join(dir, file))).map(
      (file) => `website/${DEMO_FOLDER.split(path.sep).join('/')}/${entry.folder}/${file}`,
    );
    return {
      id: entry.id,
      skill: entry.skill,
      question: entry.question,
      title: entry.title,
      prompt: entry.prompt,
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
