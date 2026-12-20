import { readFileSync } from 'node:fs';
import path from 'node:path';
import { parse } from 'yaml';
import { z } from 'astro/zod';
import { exists, readText } from './files.ts';

/**
 * The site's editorial data (src/data/skills.yaml): how the catalog groups each skill and what it
 * can change, in plain words, each backed by a quote from the repository. Everything else about a
 * skill comes from the repository itself.
 */
const evidence = z.strictObject({ quote: z.string().min(1), source: z.string().min(1) });

const reachIds = ['reads', 'asks', 'local', 'publishes'] as const;

const skill = z.strictObject({
  job: z.string(),
  reach: z.enum(reachIds),
  reachEvidence: evidence,
  bare: z.string().min(1),
  bareNote: z.string().optional(),
  bareEvidence: z.array(evidence).default([]),
  useWhen: z.array(z.string().min(1)).min(1),
  canModify: z.array(z.strictObject({ what: z.string(), when: z.string(), evidence })).default([]),
  never: z.array(evidence).default([]),
  modifiers: z.array(
    z.strictObject({
      say: z.string().min(1),
      sayIsVerbatim: z.literal(false).optional(),
      sayIn: z.string().optional(),
      effect: z.string().min(1),
      evidence,
    }),
  ).default([]),
  needs: z.array(z.string()).default([]),
  needsEvidence: z.array(evidence).default([]),
  examples: z.array(z.strictObject({ prompt: z.string().min(1), source: z.string().min(1) })).default([]),
  output: z.string().nullable().default(null),
  outputSections: z.array(z.string()).optional(),
  outputEvidence: z.array(evidence).default([]),
  vocabulary: z
    .strictObject({
      of: z.string().nullable(),
      terms: z.array(z.string()),
      meanings: z.record(z.string(), z.string()).optional(),
    })
    .optional(),
  related: z.array(z.strictObject({ skill: z.string(), basis: z.string() })).default([]),
});

const catalog = z.strictObject({
  jobs: z.array(z.strictObject({ id: z.string(), label: z.string(), question: z.string() })).min(1),
  reach: z.array(z.strictObject({ id: z.enum(reachIds), label: z.string(), text: z.string() })).length(reachIds.length),
  stoppingPoints: z.array(
    z.strictObject({
      id: z.string(),
      say: z.string().optional(),
      alsoSaidAs: z.array(z.string()).optional(),
      summary: z.string(),
      evidence,
    }),
  ),
  skills: z.record(z.string(), skill),
});

export type Evidence = z.infer<typeof evidence>;
export type ReachId = (typeof reachIds)[number];
export type CatalogSkill = z.infer<typeof skill>;
export type Catalog = z.infer<typeof catalog>;

export const CATALOG_FILE = path.join('src', 'data', 'skills.yaml');

export function loadCatalog(websiteRoot = process.cwd()): Catalog {
  const file = path.join(websiteRoot, CATALOG_FILE);
  const result = catalog.safeParse(parse(readFileSync(file, 'utf8')));
  if (!result.success) {
    const issues = result.error.issues.map((issue) => `  ${issue.path.join('.')}: ${issue.message}`).join('\n');
    throw new Error(`website/${CATALOG_FILE} does not match its schema:\n${issues}`);
  }
  return result.data;
}

/** Collapse whitespace so a quote can wrap differently from its source line. */
export function normalize(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

/**
 * Check every quote, example prompt and verbatim phrase in the catalog against the file it cites.
 * Returns one message per problem, so a wording change in a skill names every claim to update.
 */
export function checkCatalog(data: Catalog, root: string, skillNames: readonly string[]): string[] {
  const problems: string[] = [];
  const cache = new Map<string, string | null>();
  const source = (file: string): string | null => {
    if (!cache.has(file)) cache.set(file, exists(root, file) ? normalize(readText(root, file)) : null);
    return cache.get(file) ?? null;
  };
  const check = (where: string, quote: string, file: string, ignoreCase = false) => {
    const text = source(file);
    if (text === null) {
      problems.push(`${where}: cites ${file}, which does not exist.`);
      return;
    }
    const haystack = ignoreCase ? text.toLowerCase() : text;
    const needle = ignoreCase ? normalize(quote).toLowerCase() : normalize(quote);
    if (!haystack.includes(needle)) {
      problems.push(`${where}: "${quote.slice(0, 100)}" no longer appears in ${file}.`);
    }
  };

  const names = new Set(skillNames);
  const listed = Object.keys(data.skills);
  for (const name of skillNames) {
    if (!(name in data.skills)) problems.push(`skills.${name}: missing. Add an entry for every skill in skills/.`);
  }
  for (const name of listed) {
    if (!names.has(name)) problems.push(`skills.${name}: there is no skills/${name}/SKILL.md.`);
  }
  const jobs = new Set(data.jobs.map((job) => job.id));
  data.stoppingPoints.forEach((point, i) => {
    check(`stoppingPoints[${i}].evidence`, point.evidence.quote, point.evidence.source);
  });
  for (const [name, entry] of Object.entries(data.skills)) {
    const at = `skills.${name}`;
    if (!jobs.has(entry.job)) problems.push(`${at}.job: "${entry.job}" is not one of the jobs.`);
    check(`${at}.reachEvidence`, entry.reachEvidence.quote, entry.reachEvidence.source);
    entry.bareEvidence.forEach((e, i) => check(`${at}.bareEvidence[${i}]`, e.quote, e.source));
    entry.canModify.forEach((c, i) => check(`${at}.canModify[${i}]`, c.evidence.quote, c.evidence.source));
    entry.never.forEach((e, i) => check(`${at}.never[${i}]`, e.quote, e.source));
    entry.modifiers.forEach((m, i) => {
      check(`${at}.modifiers[${i}].evidence`, m.evidence.quote, m.evidence.source);
      if (m.sayIsVerbatim !== false) check(`${at}.modifiers[${i}].say`, m.say, m.sayIn ?? m.evidence.source, true);
    });
    entry.needsEvidence.forEach((e, i) => check(`${at}.needsEvidence[${i}]`, e.quote, e.source));
    entry.examples.forEach((e, i) => check(`${at}.examples[${i}]`, e.prompt, e.source));
    entry.outputEvidence.forEach((e, i) => check(`${at}.outputEvidence[${i}]`, e.quote, e.source));
    entry.related.forEach((r, i) => {
      if (!names.has(r.skill)) problems.push(`${at}.related[${i}]: no skill named ${r.skill}.`);
      if (r.skill === name) problems.push(`${at}.related[${i}]: a skill cannot be related to itself.`);
    });
  }
  return problems;
}
