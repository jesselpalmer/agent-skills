import { readFileSync } from 'node:fs';
import path from 'node:path';
import { parseDataYaml } from '../yaml-data.ts';
import { z } from 'astro/zod';
import { DIGEST_LENGTH, skillDigest } from './digest.ts';
import { exists, isFile, readText, realPath, refusal } from './files.ts';
import { isBuiltFrom, isInput, normalPath } from './inputs.ts';

/**
 * A file's path from the repository's root, written the one way every reader agrees on: forward
 * slashes, and no `./`, `..`, doubled slash, leading slash or trailing slash. Whether a claim may
 * cite it is checkCatalog's question (uncitable), so a dev server still renders while one is fixed.
 */
const repoPath = z
  .string()
  .min(1)
  .refine(
    (p) =>
      p === path.posix.normalize(p) && !p.includes('\\') && !p.startsWith('/') && !p.endsWith('/') && !p.split('/').some((part) => part === '.' || part === '..'),
    'should be a path from the repository root, such as skills/ci/SKILL.md',
  );

/**
 * Why a file can't back a claim on the site, or null when it can. A claim cites an input, written
 * from the repository's root in normal form, never the site's own text in website/, which would
 * let a claim quote itself. The site must be able to read it (refusal in files.ts), it must be a
 * file, and it must not be reached through a symbolic link, its own or a folder's: GitHub shows a
 * link as the path it points to, not the text it leads to, so the claim cites that file instead.
 */
export function uncitable(root: string, file: string): string | null {
  const normal = normalPath(file);
  if (file !== normal) return `cites ${file}, which should be written ${normal}, from the repository's root.`;
  if (!isInput(file)) {
    return isBuiltFrom(file)
      ? `cites ${file}, which is the site's own text. Cite the file in the inputs (src/lib/repo/inputs.ts) that says it, such as the skill's SKILL.md, the README or a test.`
      : `cites ${file}, which is not one of the inputs in src/lib/repo/inputs.ts, so a change to it would not build the site again.`;
  }
  const refused = refusal(root, file);
  if (refused !== null) return `cites ${file}, but ${refused}`;
  if (!exists(root, file)) return `cites ${file}, which does not exist.`;
  if (!isFile(root, file)) return `cites ${file}, which is a folder. Cite a file in it.`;
  const real = realPath(root, file);
  if (real === file) return null;
  return isInput(real)
    ? `cites ${file}, which is read through a symbolic link as ${real}. Cite ${real} itself, the file GitHub shows.`
    : `cites ${file}, which is read through a symbolic link as ${real}, the site's own text. Cite the file in the inputs that says it.`;
}

const evidence = z.strictObject({ quote: z.string().min(1), source: repoPath });

const reachIds = ['reads', 'asks', 'local', 'publishes'] as const;

/**
 * Why two skills are related, from the point of view of the skill whose entry lists the other.
 * Every kind but editorial is checked against install.py, the instructions or the README.
 */
export const relationKinds = [
  'prerequisite',
  'installs this skill',
  'named in its instructions',
  'names this skill',
  'paired in the README',
  'editorial',
] as const;

const skill = z.strictObject({
  /** The fingerprint of the skill's folder when this entry was last checked against it (digest.ts). */
  reviewed: z
    .string()
    .regex(new RegExp(`^[0-9a-f]{${DIGEST_LENGTH}}$`), `should be the ${DIGEST_LENGTH}-character fingerprint that npm run review:skills records`),
  job: z.string(),
  /** What it does, in one line, for the parts list: the site's own words, not a quote. */
  line: z.string().min(1),
  reach: z.enum(reachIds),
  reachEvidence: evidence,
  bare: z.string().min(1),
  bareNote: z.string().optional(),
  bareEvidence: z.array(evidence).default([]),
  useWhen: z.array(z.string().min(1)).min(1),
  canModify: z.array(z.strictObject({ what: z.string(), when: z.string(), evidence })).default([]),
  never: z.array(evidence).default([]),
  modifiers: z.array(
    z
      .strictObject({
        say: z.string().min(1),
        sayIsVerbatim: z.literal(false).optional(),
        /** The file that says `say`, in any letter case, when it is not the evidence's file. */
        sayIn: repoPath.optional(),
        effect: z.string().min(1),
        evidence,
      })
      .refine((m) => m.sayIsVerbatim !== false || m.sayIn === undefined, {
        message: 'sayIn names the file that says it, so it has no use with sayIsVerbatim: false',
        path: ['sayIn'],
      }),
  ).default([]),
  needs: z.array(z.string()).default([]),
  needsEvidence: z.array(evidence).default([]),
  examples: z
    .array(
      z.strictObject({
        prompt: z.string().min(1),
        source: repoPath,
        /**
         * For a prompt with none of the stopping words that still stops early, the skill's own words
         * saying so, such as deliver's "For observation alone, such as “just watch CI and report”,
         * do only this and return." Without it, a prompt for a skill that can merge is shown with no
         * Copy button.
         */
        stopsEarly: evidence.optional(),
      }),
    )
    .default([]),
  /** What a run gives back, in plain words, backed by outputEvidence. */
  output: z.string().min(1),
  /** The report's own section headings, word for word from SKILL.md. */
  outputSections: z.array(z.string().min(1)).optional(),
  outputEvidence: z.array(evidence).min(1),
  /** The fixed labels the report uses, such as panel's verdicts, word for word from SKILL.md. */
  vocabulary: z
    .strictObject({
      label: z.string().min(1),
      terms: z.array(z.string().min(1)).min(1),
      meanings: z.record(z.string(), z.string().min(1)).optional(),
    })
    .optional(),
  related: z.array(z.strictObject({ skill: z.string(), basis: z.enum(relationKinds) })).default([]),
});

function unique<T>(items: readonly T[], key: (item: T) => string): boolean {
  return new Set(items.map(key)).size === items.length;
}

/** Words to add to a request, checked in their source ignoring case and hyphens. */
const phrase = z.strictObject({ phrase: z.string().min(1), source: repoPath });

/** One exception to the merge rule, in plain words, backed by a quote. */
const mergeCase = z.strictObject({ case: z.string().min(1), text: z.string().min(1), evidence });

/**
 * The site's editorial data (src/data/skills.yaml): how the catalog groups each skill and what it
 * can change, in plain words, each backed by a quote from the repository. Everything else about a
 * skill comes from the repository itself.
 */
const catalog = z.strictObject({
  jobs: z
    .array(z.strictObject({ id: z.string(), short: z.string().min(1), label: z.string(), question: z.string() }))
    .min(1)
    .refine((jobs) => unique(jobs, (job) => job.id), 'job ids must be unique'),
  reach: z
    .array(z.strictObject({ id: z.enum(reachIds), label: z.string(), text: z.string() }))
    .length(reachIds.length)
    .refine((levels) => unique(levels, (level) => level.id), 'each reach level must appear once'),
  /** What a full run of a skill that can push and merge goes through, in order. */
  stages: z.array(z.string().min(1)).min(2),
  stoppingPoints: z
    .array(
      z.strictObject({
        /** The anchor on /trust, such as /trust#local-only. */
        id: z.string().regex(/^[a-z-]+$/),
        label: z.string().min(1),
        /** How many of `stages` a run that stops here goes through. */
        stages: z.number().int().positive(),
        say: z.array(phrase),
        /** Other wordings with the same effect. */
        alsoSaidAs: z.array(phrase).optional(),
        /** What happens at this stopping point. */
        summary: z.string().min(1),
        /** What else to know, such as what is kept. */
        note: z.string().min(1).optional(),
        evidence: z.array(evidence).min(1),
        example: z.strictObject({ prompt: z.string().min(1), source: repoPath }),
      }),
    )
    .min(2)
    .refine((points) => unique(points, (point) => point.id), 'stopping point ids must be unique'),
  greenCi: phrase.extend({ summary: z.string().min(1), evidence: z.array(evidence).min(1) }),
  /**
   * When "the checks permit" a full run to merge: the rule, the exceptions that need no further
   * consent, the ones that need yours, and the phrase that switches every exception off.
   */
  mergeRules: z.strictObject({
    rule: z.string().min(1),
    ruleEvidence: evidence,
    noConsent: z.array(mergeCase).min(1),
    consent: z.array(mergeCase).min(1),
    strict: z.strictObject({ effect: z.string().min(1), evidence }),
    /** The heading of the section that holds the rules, for a link to it. */
    heading: z.string().min(1),
    source: repoPath,
  }),
  /** What starts a full run, and what a skill the agent picks on its own may do. */
  authority: z.strictObject({ text: z.string().min(1), evidence: z.array(evidence).min(1) }),
  /** What enforces a limit, since a skill only instructs. */
  notASandbox: z.strictObject({ text: z.string().min(1), evidence: z.array(evidence).min(1) }),
  /** The README's warning about the skills that can push and merge, word for word. */
  publishWarning: evidence,
  skills: z.record(z.string(), skill),
});

export type Evidence = z.infer<typeof evidence>;
export type Phrase = z.infer<typeof phrase>;
export type StoppingPoint = z.infer<typeof catalog>['stoppingPoints'][number];
export type MergeRules = z.infer<typeof catalog>['mergeRules'];
export type ReachId = (typeof reachIds)[number];
export type RelationKind = (typeof relationKinds)[number];
export type CatalogSkill = z.infer<typeof skill>;
export type Catalog = z.infer<typeof catalog>;

export const CATALOG_FILE = path.join('src', 'data', 'skills.yaml');

export function loadCatalog(websiteRoot = process.cwd()): Catalog {
  const file = path.join(websiteRoot, CATALOG_FILE);
  const result = catalog.safeParse(parseDataYaml(readFileSync(file, 'utf8'), `website/${CATALOG_FILE}`));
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
 * The lines of a file that hold a quote, matched the way checkCatalog matches it (whitespace
 * collapsed, so a quote can span a line break), for linking each quote to where it is.
 */
export function quoteLines(raw: string, quote: string): { line: number; endLine: number } | undefined {
  const target = normalize(quote);
  if (target === '') return undefined;
  // The file with its whitespace collapsed, and where in the file each character came from.
  let text = '';
  const from: number[] = [];
  let pendingSpace = false;
  for (let i = 0; i < raw.length; i += 1) {
    const char = raw.charAt(i);
    if (/\s/.test(char)) {
      pendingSpace = text.length > 0;
      continue;
    }
    if (pendingSpace) {
      text += ' ';
      from.push(i);
      pendingSpace = false;
    }
    text += char;
    from.push(i);
  }
  const start = text.indexOf(target);
  if (start === -1) return undefined;
  const lineAt = (index: number) => raw.slice(0, index).split('\n').length;
  return { line: lineAt(from[start] ?? 0), endLine: lineAt(from[start + target.length - 1] ?? 0) };
}

/** For phrases a reader types: ignore case, and treat hyphens as spaces, so "review only" matches "A review-only request". */
function loose(text: string): string {
  return normalize(text.toLowerCase().replace(/-/g, ' '));
}

/**
 * Check every quote, example prompt and verbatim phrase in the catalog against the file it cites.
 * Returns one message per problem, so a wording change in a skill names every claim to update.
 */
export function checkCatalog(data: Catalog, root: string, skillNames: readonly string[]): string[] {
  const problems: string[] = [];
  const names = new Set(skillNames);
  // Each cited file is read and prepared once per way of matching, however many quotes cite it.
  const prepared = new Map<string, string | null>();
  const textOf = (file: string, match: 'exact' | 'case' | 'loose'): string | null => {
    const key = `${match}\0${file}`;
    if (!prepared.has(key)) {
      const text = uncitable(root, file) === null ? normalize(readText(root, file)) : null;
      prepared.set(key, text === null ? null : match === 'loose' ? loose(text) : match === 'case' ? text.toLowerCase() : text);
    }
    return prepared.get(key) ?? null;
  };
  const check = (where: string, quote: string, file: string, ignoreCase = false, hyphens = false) => {
    const match = hyphens ? 'loose' : ignoreCase ? 'case' : 'exact';
    const text = textOf(file, match);
    if (text === null) {
      problems.push(`${where}: ${uncitable(root, file)}`);
      return;
    }
    const wanted = match === 'loose' ? loose(quote) : match === 'case' ? normalize(quote).toLowerCase() : normalize(quote);
    if (!text.includes(wanted)) {
      problems.push(`${where}: "${quote.slice(0, 100)}" no longer appears in ${file}.`);
    }
  };
  const checkPhrase = (where: string, { phrase, source: file }: Phrase) => check(where, phrase, file, true, true);
  // An example prompt must be a whole code span or a whole line of its file, with or without the
  // agent's prefix, so a prompt cut short (as a YAML comment cuts "Fix issue #42") fails. It must
  // also start with a skill's name, because pages show it as /name and split the name off.
  const wholes = new Map<string, ReadonlySet<string>>();
  const checkPrompt = (where: string, prompt: string, file: string, skill?: string) => {
    const why = uncitable(root, file);
    if (why !== null) {
      problems.push(`${where}: ${why}`);
      return;
    }
    let whole = wholes.get(file);
    if (whole === undefined) {
      const raw = readText(root, file);
      whole = new Set([...[...raw.matchAll(/`([^`\n]+)`/g)].map((m) => normalize(m[1] ?? '')), ...raw.split('\n').map((line) => normalize(line))]);
      wholes.set(file, whole);
    }
    if (!['', '/', '$'].some((prefix) => whole.has(normalize(`${prefix}${prompt}`)))) {
      problems.push(`${where}: "${prompt.slice(0, 100)}" is not a whole code span or line in ${file}.`);
    }
    const first = prompt.split(' ')[0] ?? '';
    if (skill !== undefined ? first !== skill : !names.has(first)) {
      problems.push(`${where}: "${prompt.slice(0, 100)}" should start with ${skill ?? 'the name of the skill it runs'}.`);
    }
  };

  const listed = Object.keys(data.skills);
  for (const name of skillNames) {
    if (!(name in data.skills)) problems.push(`skills.${name}: missing. Add an entry for every skill in skills/.`);
  }
  for (const name of listed) {
    if (!names.has(name)) problems.push(`skills.${name}: there is no skills/${name}/SKILL.md.`);
  }
  const jobs = new Set(data.jobs.map((job) => job.id));
  data.stoppingPoints.forEach((point, i) => {
    const at = `stoppingPoints[${i}]`;
    point.evidence.forEach((e, j) => check(`${at}.evidence[${j}]`, e.quote, e.source));
    point.say.forEach((p, j) => checkPhrase(`${at}.say[${j}]`, p));
    point.alsoSaidAs?.forEach((p, j) => checkPhrase(`${at}.alsoSaidAs[${j}]`, p));
    checkPrompt(`${at}.example`, point.example.prompt, point.example.source);
    const previous = data.stoppingPoints[i - 1];
    if (previous !== undefined && point.stages <= previous.stages) {
      problems.push(`${at}.stages: each stopping point must go further than the one before it.`);
    }
    // Only the full run needs no words; the page says "Say nothing" for an empty list.
    if (point.say.length === 0 && i < data.stoppingPoints.length - 1) {
      problems.push(`${at}.say: only the last stopping point, the full run, can have no words to say.`);
    }
  });
  const last = data.stoppingPoints.at(-1);
  if (last !== undefined && last.stages !== data.stages.length) {
    problems.push(`stoppingPoints: the last one should go through all ${data.stages.length} stages, not ${last.stages}.`);
  }
  if (last !== undefined && last.say.length > 0) {
    problems.push('stoppingPoints: the last one is the full run, which needs no words, so its say list should be empty.');
  }
  checkPhrase('greenCi', data.greenCi);
  data.greenCi.evidence.forEach((e, j) => check(`greenCi.evidence[${j}]`, e.quote, e.source));
  const rules = data.mergeRules;
  check('mergeRules.ruleEvidence', rules.ruleEvidence.quote, rules.ruleEvidence.source);
  for (const [key, cases] of [['noConsent', rules.noConsent], ['consent', rules.consent]] as const) {
    cases.forEach((c, j) => check(`mergeRules.${key}[${j}].evidence`, c.evidence.quote, c.evidence.source));
  }
  check('mergeRules.strict.evidence', rules.strict.evidence.quote, rules.strict.evidence.source);
  const rulesUncitable = uncitable(root, rules.source);
  if (rulesUncitable !== null) {
    problems.push(`mergeRules.source: ${rulesUncitable}`);
  } else if (!readText(root, rules.source).split('\n').some((line) => line.replace(/^#+\s*/, '') === rules.heading && line.startsWith('#'))) {
    problems.push(`mergeRules.heading: "${rules.heading}" is not a heading in ${rules.source}.`);
  }
  data.authority.evidence.forEach((e, j) => check(`authority.evidence[${j}]`, e.quote, e.source));
  data.notASandbox.evidence.forEach((e, j) => check(`notASandbox.evidence[${j}]`, e.quote, e.source));
  check('publishWarning', data.publishWarning.quote, data.publishWarning.source);
  for (const [name, entry] of Object.entries(data.skills)) {
    const at = `skills.${name}`;
    // Quotes catch a reworded sentence; this catches every other change to what the skill does.
    if (names.has(name)) {
      const digest = skillDigest(root, name);
      if (entry.reviewed !== digest) {
        problems.push(
          `${at}.reviewed: skills/${name} has changed since this entry was checked against it (fingerprint ${entry.reviewed}, now ${digest}). Reread the entry against the skill, update what no longer holds, then run npm run review:skills -- ${name} in website/.`,
        );
      }
    }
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
    entry.examples.forEach((e, i) => {
      checkPrompt(`${at}.examples[${i}]`, e.prompt, e.source, name);
      if (e.stopsEarly !== undefined) check(`${at}.examples[${i}].stopsEarly`, e.stopsEarly.quote, e.stopsEarly.source);
    });
    entry.outputEvidence.forEach((e, i) => check(`${at}.outputEvidence[${i}]`, e.quote, e.source));
    const instructions = `skills/${name}/SKILL.md`;
    entry.outputSections?.forEach((heading, i) => check(`${at}.outputSections[${i}]`, heading, instructions));
    if (entry.vocabulary !== undefined) {
      const { terms, meanings = {} } = entry.vocabulary;
      terms.forEach((term, i) => check(`${at}.vocabulary.terms[${i}]`, term, instructions));
      for (const [term, meaning] of Object.entries(meanings)) {
        if (!terms.includes(term)) problems.push(`${at}.vocabulary.meanings: "${term}" is not one of the terms.`);
        check(`${at}.vocabulary.meanings.${term}`, meaning, instructions);
      }
    }
    entry.related.forEach((r, i) => {
      if (!names.has(r.skill)) problems.push(`${at}.related[${i}]: no skill named ${r.skill}.`);
      if (r.skill === name) problems.push(`${at}.related[${i}]: a skill cannot be related to itself.`);
    });
  }
  return problems;
}
