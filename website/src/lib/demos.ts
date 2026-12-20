import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { parse } from 'yaml';
import { z } from 'astro/zod';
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

const config = z.strictObject({
  recording: z.strictObject({
    model: z.string(),
    date: z.string(),
    commit: z.string().regex(/^[0-9a-f]{40}$/),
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
      caveats: z.array(z.strictObject({ text: z.string(), quote: z.string() })),
    }),
  ),
});

export type DemoStep = z.infer<typeof step>;
export type Recording = z.infer<typeof config>['recording'];

export interface Demo {
  id: string;
  skill: string;
  title: string;
  /** The prompt as the person typed it, with the agent's prefix. */
  prompt: string;
  steps: DemoStep[];
  highlights: DemoStep[];
  /** The report the agent showed, as Markdown. */
  report: string;
  /** The report's opening and the sections the home page shows. */
  reportSummary: string;
  caveats: { text: string; quote: string }[];
  /** Repository paths of the recording's files, for links to the raw record. */
  files: string[];
  folder: string;
}

export interface Demos {
  recording: Recording;
  demos: Demo[];
  problems: string[];
}

const DEMO_FOLDER = path.join('src', 'data', 'demos');

/** The report's text before its first ## heading, plus the named ## sections. */
export function reportSummary(report: string, sections: readonly string[], where: string): string {
  const parts = report.replace(/\r\n/g, '\n').split(/^(?=## )/m);
  const intro = (parts[0] ?? '').replace(/^# .*\n/, '').trim();
  const chosen = sections.map((heading) => {
    const section = parts.find((part) => part.startsWith(`## ${heading}\n`));
    if (section === undefined) throw new Error(`${where} has no "## ${heading}" section for the home page.`);
    return section.trim();
  });
  return [intro, ...chosen].join('\n\n');
}

export function loadDemos(websiteRoot = process.cwd()): Demos {
  const folder = path.join(websiteRoot, DEMO_FOLDER);
  const data = config.parse(parse(readFileSync(path.join(websiteRoot, 'src', 'data', 'demos.yaml'), 'utf8')));
  const readme = normalize(readFileSync(path.join(folder, 'README.md'), 'utf8'));
  const problems: string[] = [];
  const demos = data.demos.map((entry) => {
    const where = `src/data/demos.yaml (${entry.id})`;
    const dir = path.join(folder, entry.folder);
    const steps = z.array(step).parse(JSON.parse(readFileSync(path.join(dir, 'steps.json'), 'utf8')));
    const numbers = steps.map((s) => s.n);
    if (numbers.some((n, i) => n !== i + 1)) problems.push(`${entry.folder}/steps.json: steps are not numbered 1 to ${steps.length} in order`);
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
    for (const caveat of entry.caveats) {
      if (!readme.includes(normalize(caveat.quote))) problems.push(`${where}: caveat quote not found in src/data/demos/README.md: "${caveat.quote}"`);
    }
    const report = readFileSync(path.join(dir, 'report.md'), 'utf8');
    let summary = '';
    try {
      summary = reportSummary(report, entry.reportSections, `${entry.folder}/report.md`);
    } catch (error) {
      problems.push(error instanceof Error ? error.message : String(error));
    }
    const files = ['steps.json', 'report.md', 'actions.md', 'lead-notes.md', 'reviewer-1-general.md', 'reviewer-2-boundary.md', 'reviewer-3-failures.md']
      .filter((file) => existsSync(path.join(dir, file)))
      .map((file) => `website/${DEMO_FOLDER.split(path.sep).join('/')}/${entry.folder}/${file}`);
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
    } satisfies Demo;
  });
  return { recording: data.recording, demos, problems };
}

let cached: Demos | undefined;

/** The demos for a page. Builds stop on any problem, like the skill catalog. */
export function getDemos(): Demos {
  const dev = Boolean(import.meta.env?.DEV) && process.env['VITEST'] === undefined;
  if (cached !== undefined && !dev) return cached;
  const demos = loadDemos();
  if (demos.problems.length > 0) {
    const message = `The recorded demos disagree with demos.yaml:\n${demos.problems.map((p) => `  - ${p}`).join('\n')}`;
    if (dev || process.env['CODEPAIL_ALLOW_STALE'] === '1') console.warn(message);
    else throw new Error(message);
  }
  cached = demos;
  return demos;
}
