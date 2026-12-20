import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { parse } from 'yaml';
import { z } from 'astro/zod';
import { devServer, reportProblems } from './problems.ts';
import { normalize } from './repo/catalog.ts';

/**
 * Recorded skill runs. The files in src/data/demos/ are the recording, unchanged; demos.yaml
 * says which runs the site shows, which steps the home page plays, and the caveats each run
 * needs. Prompts and caveats are checked against the recording's own README.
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
      title: z.string(),
      prompt: z.string(),
      reportSections: z.array(z.string()),
      highlights: z.array(z.number().int().positive()).min(1),
      caveats: z.array(caveat),
    }),
  ),
});

export type DemoStep = z.infer<typeof step>;
export type Recording = z.infer<typeof config>['recording'];
export type DemoConfig = z.infer<typeof config>;

export interface Demo {
  readonly id: string;
  readonly skill: string;
  readonly title: string;
  /** The prompt as the person typed it, with the agent's prefix. */
  readonly prompt: string;
  readonly steps: readonly DemoStep[];
  readonly highlights: readonly DemoStep[];
  /** The report the agent showed, as Markdown. */
  readonly report: string;
  /** The report's opening and the sections the home page shows. */
  readonly reportSummary: string;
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

/** The report's text before its first ## heading (without its # title), plus the named ## sections. */
export function reportSummary(report: string, sections: readonly string[], where: string): string {
  const parts = report.replace(/\r\n/g, '\n').split(/^(?=## )/m);
  const head = parts[0] ?? '';
  const intro = head.startsWith('## ') ? '' : head.replace(/^# .*\n/, '').trim();
  const chosen = sections.map((heading) => {
    const section = parts.find((part) => part.startsWith(`## ${heading}\n`));
    if (section === undefined) throw new Error(`${where} has no "## ${heading}" section for the home page.`);
    return section.trim();
  });
  return [intro, ...chosen].filter((part) => part !== '').join('\n\n');
}

export function loadDemos(websiteRoot = process.cwd()): Demos {
  const folder = path.join(websiteRoot, DEMO_FOLDER);
  const configFile = path.join('src', 'data', 'demos.yaml');
  const data = parseFile(config, parse(readFileSync(path.join(websiteRoot, configFile), 'utf8')), `website/${configFile}`);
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
    // The home page plays the highlights in order, so they must be distinct steps, in the run's order.
    if (entry.highlights.some((n, i) => i > 0 && n <= (entry.highlights[i - 1] ?? 0))) {
      problems.push(`${where}: highlights must be distinct step numbers in increasing order`);
    }
    const byNumber = new Map(steps.map((s) => [s.n, s]));
    const highlights = entry.highlights.flatMap((n) => {
      const found = byNumber.get(n);
      if (found === undefined) problems.push(`${where}: highlight ${n} is not a step of ${entry.folder}`);
      return found ? [found] : [];
    });
    // The whole prompt, as a code span, so a prompt cut short still fails.
    if (!readme.includes(normalize(`\`${entry.prompt}\``))) {
      problems.push(`${where}: the prompt is not in src/data/demos/README.md as written there`);
    }
    for (const { quote } of entry.caveats) {
      if (!readme.includes(normalize(quote))) problems.push(`${where}: caveat quote not found in src/data/demos/README.md: "${quote}"`);
    }
    const report = readFileSync(path.join(dir, 'report.md'), 'utf8');
    let summary = '';
    try {
      summary = reportSummary(report, entry.reportSections, `${entry.folder}/report.md`);
    } catch (error) {
      problems.push(error instanceof Error ? error.message : String(error));
    }
    const files = RECORD_FILES.filter((file) => existsSync(path.join(dir, file))).map(
      (file) => `website/${DEMO_FOLDER.split(path.sep).join('/')}/${entry.folder}/${file}`,
    );
    return {
      id: entry.id,
      skill: entry.skill,
      title: entry.title,
      prompt: entry.prompt,
      steps,
      highlights,
      report,
      reportSummary: summary,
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

let cached: Demos | undefined;

/** The recorded runs, loaded once per build. Like the skill catalog, any problem stops the build. */
export function getDemos(): Demos {
  if (cached !== undefined && !devServer()) return cached;
  const demos = loadDemos();
  reportProblems('The recorded demos disagree with demos.yaml', demos.problems);
  cached = demos;
  return demos;
}
