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

const caveat = z.strictObject({ text: z.string().min(1), quote: z.string().min(1) });

/** One row of a result card: a sentence, or a short list. */
const fact = z.union([
  z.strictObject({ label: z.string().min(1), text: z.string().min(1) }),
  z.strictObject({ label: z.string().min(1), items: z.array(z.string().min(1)).min(1) }),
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
  /** Repository paths of the recording's files, for links to the raw record. */
  readonly files: readonly string[];
  readonly folder: string;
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

export function loadDemos(websiteRoot = process.cwd()): Demos {
  const folder = path.join(websiteRoot, DEMO_FOLDER);
  const configFile = path.join('src', 'data', 'demos.yaml');
  const data = parseFile(config, parseDataYaml(readFileSync(path.join(websiteRoot, configFile), 'utf8'), `website/${configFile}`), `website/${configFile}`);
  const readme = normalize(readFileSync(path.join(folder, 'README.md'), 'utf8'));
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
      for (const line of 'text' in f ? [f.text] : f.items) problems.push(...checkAgainst(line, report, `${where} result.facts[${i}]`));
    });
    // The step count comes from the recording itself.
    problems.push(...checkAgainst(entry.touched, `${report}\n${steps.length} steps`, `${where} touched`));
    problems.push(...checkAgainst(entry.where, report, `${where} where`));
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
      result: entry.result,
      steps,
      picked,
      report,
      caveats: entry.caveats,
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
