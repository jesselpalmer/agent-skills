import { parse } from 'yaml';
import { z } from 'astro/zod';
import { reportProblems } from '../problems.ts';
import { checkCatalog, loadCatalog, type Catalog, type CatalogSkill, type RelationKind } from './catalog.ts';
import { exists, listFiles, listFolders, readText, repoRoot } from './files.ts';
import { requireString, splitFrontmatter } from './frontmatter.ts';
import { alsoInstalls, installerFacts, installerText, parseRequirements, type InstallerFacts, type Requirements } from './installer.ts';
import { parseReadme, type Readme, type ReadmeSkillRow } from './readme.ts';
import { invokedSkill, parseScenarios, type Scenario } from './scenarios.ts';
import { repositoryVersion } from './version.ts';

export type { Catalog, CatalogSkill, Evidence, MergeRules, Phrase, ReachId, RelationKind, StoppingPoint } from './catalog.ts';
export type { InstallerFacts } from './installer.ts';
export type { CompatibilityRow, InvocationRow, Readme, ReadmeSkillRow } from './readme.ts';
export type { Scenario } from './scenarios.ts';

/** The behavior checks for a skill and the file they come from. */
export interface SkillChecks {
  /** tests/<name>.md, or tests/workflows.md for skills checked there. */
  readonly file: string;
  readonly scenarios: readonly Scenario[];
}

/**
 * What a file in a skill's folder is, as the site describes it: the instructions (SKILL.md), the
 * entry an agent's skill picker shows (agents/openai.yaml), a script the instructions run, or a
 * document they point to.
 */
export type SkillFileKind = 'instructions' | 'agent entry' | 'script' | 'checksums' | 'document';

/** The kind of a file in a skill's folder, from its path there, or null for a file the site can't describe yet. */
export function skillFileKind(name: string): SkillFileKind | null {
  if (name === 'SKILL.md') return 'instructions';
  if (/^agents\/[^/]+\.ya?ml$/.test(name)) return 'agent entry';
  if (name.endsWith('.md')) return 'document';
  if (name.endsWith('SHA256SUMS')) return 'checksums';
  if (name.startsWith('scripts/') || /\.(?:py|sh|bash|js|mjs|cjs|ts|rb|pl|ps1)$/.test(name)) return 'script';
  return null;
}

/** A file in a skill's folder. */
export interface SkillFile {
  /** Repository path, such as skills/prune/scripts/delete_local.py. */
  readonly path: string;
  /** Path inside the skill's folder, such as scripts/delete_local.py. */
  readonly name: string;
  readonly kind: SkillFileKind;
  readonly lines: number;
  /** Words in the instructions or a document; null for other kinds. */
  readonly words: number | null;
}

/** A skill's job number and its place in the job, such as "3.3". */
export type SkillNumber = `${number}.${number}`;

/** Everything the site knows about one skill. */
export interface Skill {
  readonly name: string;
  /** Job number and place in the job, such as "3.3". The drawing on the home page and the skill list share it. */
  readonly number: SkillNumber;
  /** Display name from agents/openai.yaml, such as "CI Diagnosis". */
  readonly title: string;
  /** Short description from agents/openai.yaml. */
  readonly tagline: string;
  /** The description from SKILL.md, which agents use to choose the skill. */
  readonly description: string;
  /** The description's "Skip ..." sentences, if it has any. */
  readonly skipWhen: string | null;
  /** The prompt Codex offers for this skill (agents/openai.yaml). */
  readonly codexPrompt: string;
  readonly workflowVersion: string;
  /** SKILL.md without its frontmatter. */
  readonly body: string;
  /** Repository path of SKILL.md. */
  readonly path: string;
  /** Every file in the skill's folder, sorted, SKILL.md included. */
  readonly files: readonly SkillFile[];
  /** Lines of SKILL.md. */
  readonly lines: number;
  /** Words in SKILL.md, counted as whitespace-separated runs. Skill length is given in words because a line is a paragraph. */
  readonly words: number;
  /** Skills it needs directly (install.py REQUIRES). */
  readonly requires: readonly string[];
  /** Every skill the installer adds with it, prerequisites first. */
  readonly installs: readonly string[];
  /** Skills that need this one directly. */
  readonly requiredBy: readonly string[];
  /** Its row in the README's skill table. */
  readonly readme: ReadmeSkillRow;
  /** Behavior checks from tests/<name>.md, or rows of tests/workflows.md that invoke it. Null only when a problem says so. */
  readonly checks: SkillChecks | null;
  readonly catalog: CatalogSkill;
}

export interface Job {
  readonly id: string;
  /** 1 for the first job, and so on. */
  readonly number: number;
  /** One word, such as "Check", for the drawing's key. */
  readonly short: string;
  readonly label: string;
  readonly question: string;
  readonly skills: readonly Skill[];
}

export interface Repository {
  readonly root: string;
  /** Every skill, in catalog order (grouped by job). */
  readonly skills: readonly Skill[];
  readonly byName: ReadonlyMap<string, Skill>;
  readonly jobs: readonly Job[];
  readonly reach: Catalog['reach'];
  readonly stages: Catalog['stages'];
  readonly stoppingPoints: Catalog['stoppingPoints'];
  readonly greenCi: Catalog['greenCi'];
  readonly mergeRules: Catalog['mergeRules'];
  readonly authority: Catalog['authority'];
  readonly notASandbox: Catalog['notASandbox'];
  readonly publishWarning: Catalog['publishWarning'];
  readonly installer: InstallerFacts;
  readonly readme: Readme;
  readonly requirements: Requirements;
  /** The workflow version every skill shares. */
  readonly workflowVersion: string;
  /** Problems that make the site disagree with the repository. Empty when consistent. */
  readonly problems: readonly string[];
}

const SENTENCE = /[^.!?]+[.!?]+(?=\s|$)/g;

/** The description's sentences that start with "Skip", which say when not to use the skill. */
export function skipSentence(description: string): string | null {
  const sentences = description.match(SENTENCE)?.map((s) => s.trim()) ?? [];
  const skips = sentences.filter((s) => s.startsWith('Skip '));
  return skips.length > 0 ? skips.join(' ') : null;
}

const openAiFile = z.object({
  interface: z.object({
    display_name: z.string().trim().min(1),
    short_description: z.string().trim().min(1),
    default_prompt: z.string().trim().min(1),
  }),
});

function openAiInterface(root: string, name: string): z.infer<typeof openAiFile>['interface'] {
  const file = `skills/${name}/agents/openai.yaml`;
  const result = openAiFile.safeParse(parse(readText(root, file)));
  if (!result.success) {
    const issues = result.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`).join('; ');
    throw new Error(`${file} needs interface.display_name, short_description and default_prompt (${issues}).`);
  }
  return result.data.interface;
}

/** Lines in a file, not counting the newline that ends the last one. */
export function countLines(text: string): number {
  return text === '' ? 0 : text.split('\n').length - (text.endsWith('\n') ? 1 : 0);
}

/**
 * A file's first lines, through line `count`, which must end a paragraph: a line of text that is no
 * heading, no heading's underline and no rule, such as the --- around front matter, then a blank
 * line or the end of the file. Throws otherwise, so lines added above, as license: MIT was to each
 * SKILL.md, stop the build rather than cut the excerpt short.
 */
export function openingLines(text: string, count: number, file: string): string[] {
  const all = text.split('\n');
  const shown = all.slice(0, Math.min(count, countLines(text)));
  const last = (shown.at(-1) ?? '').trim();
  if (last === '' || /^#{1,6}(?:\s|$)/.test(last) || /^[-=_*](?:[ \t]*[-=_*])*$/.test(last) || (all[shown.length] ?? '').trim() !== '') {
    throw new Error(`${file}: an excerpt of its first ${count} lines ends where no paragraph does. Show it through the last line of a paragraph.`);
  }
  return shown;
}

/** Words as whitespace-separated runs, the same count as Python's len(text.split()). */
export function countWords(text: string): number {
  return text.split(/\s+/).filter((word) => word !== '').length;
}

/** Whether a skill's instructions mention another skill, as `name` or at the start of a code span. */
function mentions(body: string, name: string): boolean {
  return body.includes(`\`${name}\``) || new RegExp(`\`${name}\\s`).test(body);
}

/** Whether one README line names both skills, as code or as words. */
function pairedInReadme(readme: string, a: string, b: string): boolean {
  const named = (line: string, name: string) => line.includes(`\`${name}`) || line.includes(` ${name} `);
  return readme.split('\n').some((line) => named(line, a) && named(line, b));
}

/** Whether the reason the catalog gives for relating two skills holds. Editorial links aren't checked. */
function relationHolds(kind: RelationKind, skill: Skill, other: Skill, readme: string): boolean {
  switch (kind) {
    case 'prerequisite':
      return skill.installs.includes(other.name);
    case 'installs this skill':
      return other.installs.includes(skill.name);
    case 'named in its instructions':
      return mentions(skill.body, other.name);
    case 'names this skill':
      return mentions(other.body, skill.name);
    case 'paired in the README':
      return pairedInReadme(readme, skill.name, other.name);
    case 'editorial':
      return true;
  }
}

export function loadRepository(root = repoRoot(), websiteRoot = process.cwd()): Repository {
  const problems: string[] = [];
  const names = listFolders(root, 'skills').filter((name) => exists(root, `skills/${name}/SKILL.md`));
  const nameSet = new Set(names);
  const installerSource = installerText(readText(root, 'install.py'));
  const requirements = parseRequirements(installerSource);
  const installer = installerFacts(installerSource);
  problems.push(...installer.problems);
  const readmeText = readText(root, 'README.md');
  const readme = parseReadme(readmeText);
  const catalog = loadCatalog(websiteRoot);
  problems.push(...checkCatalog(catalog, root, names).map((p) => `website/src/data/skills.yaml ${p}`));

  for (const name of names) {
    if (!requirements.has(name)) problems.push(`install.py REQUIRES has no entry for ${name}.`);
  }
  for (const name of requirements.keys()) {
    if (!nameSet.has(name)) problems.push(`install.py REQUIRES lists ${name}, which has no skills/${name}/SKILL.md.`);
  }
  const readmeRows = new Map(readme.skills.map((row) => [row.name, row]));
  for (const name of names) {
    if (!readmeRows.has(name)) problems.push(`README.md's skill table has no row for ${name}.`);
  }
  for (const row of readme.skills) {
    if (!nameSet.has(row.name)) problems.push(`README.md's skill table lists ${row.name}, which is not in skills/.`);
  }

  const workflowFile = 'tests/workflows.md';
  const workflows = exists(root, workflowFile)
    ? parseScenarios(readText(root, workflowFile), workflowFile)
    : { scenarios: [], problems: [] };
  problems.push(...workflows.problems);

  const checksFor = (name: string): SkillChecks | null => {
    const own = `tests/${name}.md`;
    if (exists(root, own)) {
      const parsed = parseScenarios(readText(root, own), own);
      problems.push(...parsed.problems);
      return parsed.scenarios.length > 0 ? { file: own, scenarios: parsed.scenarios } : null;
    }
    const rows = workflows.scenarios.filter((s) => invokedSkill(s.prompt, names) === name);
    return rows.length > 0 ? { file: workflowFile, scenarios: rows } : null;
  };

  // Numbers follow the catalog: the job's place among the jobs, then the skill's place in its job.
  const numbers = new Map<string, SkillNumber>();
  catalog.jobs.forEach((job, j) => {
    Object.entries(catalog.skills)
      .filter(([, entry]) => entry.job === job.id)
      .forEach(([name], i) => numbers.set(name, `${j + 1}.${i + 1}`));
  });

  const build = (name: string): Skill | null => {
    const path = `skills/${name}/SKILL.md`;
    const text = readText(root, path);
    const { data, body } = splitFrontmatter(text, path);
    const declared = requireString(data, 'name', path);
    if (declared !== name) problems.push(`${path} is named ${declared}; the folder is ${name}.`);
    const description = requireString(data, 'description', path);
    const skipWhen = skipSentence(description);
    if (skipWhen === null && /\bSkip\b/.test(description)) {
      problems.push(`${path}: the description mentions "Skip", but no sentence starts with it, so the site can't show when to skip ${name}.`);
    }
    const metadata = data['metadata'];
    const version = metadata !== null && typeof metadata === 'object' ? (metadata as Record<string, unknown>)['workflow-version'] : undefined;
    if (typeof version !== 'string' && typeof version !== 'number') problems.push(`${path} has no metadata.workflow-version.`);
    const ui = openAiInterface(root, name);
    const entry = catalog.skills[name];
    const row = readmeRows.get(name);
    // Problems above already name a skill that the catalog, README or installer doesn't know.
    if (entry === undefined || row === undefined || !requirements.has(name)) return null;

    const checks = checksFor(name);
    if (checks === null) {
      problems.push(`${name} has no test cases. Add tests/${name}.md, or a row of ${workflowFile} that starts with \`${name}\`.`);
    }
    const installs = alsoInstalls(requirements, name);
    const readmeInstalls = [...row.alsoInstalls].sort();
    if (readmeInstalls.join() !== [...installs].sort().join()) {
      problems.push(
        `README.md says ${name} also installs ${row.alsoInstalls.join(', ') || 'nothing'}, ` +
          `but install.py installs ${installs.join(', ') || 'nothing'}.`,
      );
    }
    const folder = `skills/${name}`;
    const files = listFiles(root, folder).map((file): SkillFile => {
      const kind = skillFileKind(file);
      if (kind === null) {
        problems.push(
          `${folder}/${file}: the site calls each file in a skill's folder instructions, an agent entry, a script or a ` +
            "document, and can't tell which this is. Add its kind to skillFileKind in website/src/lib/repo/index.ts.",
        );
      }
      const text = readText(root, `${folder}/${file}`);
      const prose = kind === 'instructions' || kind === 'document';
      return { path: `${folder}/${file}`, name: file, kind: kind ?? 'document', lines: countLines(text), words: prose ? countWords(text) : null };
    });
    return {
      name,
      number: numbers.get(name) ?? '0.0',
      title: ui.display_name,
      tagline: ui.short_description,
      description,
      skipWhen,
      codexPrompt: ui.default_prompt,
      workflowVersion: typeof version === 'string' || typeof version === 'number' ? String(version) : '',
      body,
      path,
      files,
      lines: countLines(text),
      words: countWords(text),
      requires: [...(requirements.get(name) ?? [])],
      installs,
      requiredBy: names.filter((other) => requirements.get(other)?.includes(name)),
      readme: row,
      checks,
      catalog: entry,
    };
  };

  // Catalog order, which groups skills by job. A skill the catalog doesn't know is still parsed, so
  // its files are checked, but build() leaves it out and the problems above name it.
  const order = [...Object.keys(catalog.skills).filter((n) => nameSet.has(n)), ...names.filter((n) => !(n in catalog.skills))];
  const skills = order.map(build).filter((skill): skill is Skill => skill !== null);
  const byName = new Map(skills.map((skill) => [skill.name, skill]));

  for (const skill of skills) {
    skill.catalog.related.forEach((relation, i) => {
      const other = byName.get(relation.skill);
      if (other === undefined) return; // checkCatalog reports unknown skills.
      if (!relationHolds(relation.basis, skill, other, readmeText)) {
        problems.push(`website/src/data/skills.yaml skills.${skill.name}.related[${i}]: ${other.name} is not "${relation.basis}".`);
      }
    });
  }

  const versions = new Set(skills.map((skill) => skill.workflowVersion));
  if (versions.size > 1) problems.push(`Skills disagree on workflow-version: ${[...versions].join(', ')}.`);

  return {
    root,
    skills,
    byName,
    jobs: catalog.jobs.map((job, i) => ({ ...job, number: i + 1, skills: skills.filter((s) => s.catalog.job === job.id) })),
    reach: catalog.reach,
    stages: catalog.stages,
    stoppingPoints: catalog.stoppingPoints,
    greenCi: catalog.greenCi,
    mergeRules: catalog.mergeRules,
    authority: catalog.authority,
    notASandbox: catalog.notASandbox,
    publishWarning: catalog.publishWarning,
    installer,
    readme,
    requirements,
    workflowVersion: [...versions][0] ?? '',
    problems,
  };
}

/** The skill with this name. Throws rather than letting a page quietly leave it out. */
export function skillByName(repo: Repository, name: string): Skill {
  const skill = repo.byName.get(name);
  if (skill === undefined) {
    throw new Error(`The site names a skill "${name}" that isn't in skills/. Restart the dev server if you just added or renamed one.`);
  }
  return skill;
}

let cached: { repository: Repository; version: number } | undefined;

/**
 * The repository as the site sees it, loaded once per build. Problems stop the build (see
 * ../problems.ts). The dev server loads it again after a file the site reads changes (version.ts).
 */
export function getRepository(): Repository {
  const version = repositoryVersion();
  if (cached !== undefined && cached.version === version) return cached.repository;
  const repository = loadRepository();
  reportProblems('The website disagrees with the repository', repository.problems);
  cached = { repository, version };
  return repository;
}
