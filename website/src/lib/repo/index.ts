import { parse } from 'yaml';
import { checkCatalog, loadCatalog, type Catalog, type CatalogSkill } from './catalog.ts';
import { exists, listFiles, listFolders, readText, repoRoot } from './files.ts';
import { requireString, splitFrontmatter } from './frontmatter.ts';
import { alsoInstalls, parseRequirements, type Requirements } from './installer.ts';
import { parseReadme, type Readme, type ReadmeSkillRow } from './readme.ts';
import { invokedSkill, parseScenarios, type Scenario } from './scenarios.ts';

export type { Catalog, CatalogSkill, Evidence, ReachId } from './catalog.ts';
export type { CompatibilityRow, InvocationRow, Readme, ReadmeSkillRow } from './readme.ts';
export type { Scenario } from './scenarios.ts';

/** Everything the site knows about one skill. */
export interface Skill {
  name: string;
  /** Display name from agents/openai.yaml, such as "CI Diagnosis". */
  title: string;
  /** Short description from agents/openai.yaml. */
  tagline: string;
  /** The description from SKILL.md, which agents use to choose the skill. */
  description: string;
  /** The description's "Skip ..." sentence, if it has one. */
  skipWhen: string | null;
  /** The prompt Codex offers for this skill (agents/openai.yaml). */
  codexPrompt: string;
  workflowVersion: string;
  /** SKILL.md without its frontmatter. */
  body: string;
  /** Repository path of SKILL.md. */
  path: string;
  /** Files in the skill's folder, relative to it. */
  files: string[];
  lines: number;
  /** Skills it needs directly (install.py REQUIRES). */
  requires: string[];
  /** Every skill the installer adds with it, prerequisites first. */
  installs: string[];
  /** Skills that need this one directly. */
  requiredBy: string[];
  /** Its row in the README's skill table. */
  readme: ReadmeSkillRow;
  /** Behavior checks from tests/<name>.md, or rows of tests/workflows.md that invoke it. */
  scenarios: Scenario[];
  /** The file its scenarios come from. */
  scenarioFile: string | null;
  catalog: CatalogSkill;
}

export interface Job {
  id: string;
  label: string;
  question: string;
  skills: Skill[];
}

export interface Repository {
  root: string;
  /** Every skill, in catalog order (grouped by job). */
  skills: Skill[];
  byName: ReadonlyMap<string, Skill>;
  jobs: Job[];
  reach: Catalog['reach'];
  stoppingPoints: Catalog['stoppingPoints'];
  readme: Readme;
  requirements: Requirements;
  /** The workflow version every skill shares. */
  workflowVersion: string;
  /** Problems that make the site disagree with the repository. Empty when consistent. */
  problems: string[];
}

const SENTENCE = /[^.!?]+[.!?]+(?=\s|$)/g;

function skipSentence(description: string): string | null {
  const sentences = description.match(SENTENCE)?.map((s) => s.trim()) ?? [];
  const skips = sentences.filter((s) => s.startsWith('Skip '));
  return skips.length > 0 ? skips.join(' ') : null;
}

interface OpenAiInterface {
  display_name: string;
  short_description: string;
  default_prompt: string;
}

function openAiInterface(root: string, name: string): OpenAiInterface {
  const file = `skills/${name}/agents/openai.yaml`;
  const data = parse(readText(root, file)) as { interface?: Partial<OpenAiInterface> } | null;
  const ui = data?.interface;
  for (const key of ['display_name', 'short_description', 'default_prompt'] as const) {
    if (typeof ui?.[key] !== 'string' || ui[key].trim() === '') {
      throw new Error(`${file} needs interface.${key}.`);
    }
  }
  return ui as OpenAiInterface;
}

export function loadRepository(root = repoRoot(), websiteRoot = process.cwd()): Repository {
  const problems: string[] = [];
  const names = listFolders(root, 'skills').filter((name) => exists(root, `skills/${name}/SKILL.md`));
  const nameSet = new Set(names);
  const requirements = parseRequirements(readText(root, 'install.py'));
  const readme = parseReadme(readText(root, 'README.md'));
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

  const workflowRows = parseScenarios(
    exists(root, 'tests/workflows.md') ? readText(root, 'tests/workflows.md') : '',
    'tests/workflows.md',
  );

  const build = (name: string): Skill | null => {
    const path = `skills/${name}/SKILL.md`;
    const text = readText(root, path);
    const { data, body } = splitFrontmatter(text, path);
    const declared = requireString(data, 'name', path);
    if (declared !== name) problems.push(`${path} is named ${declared}; the folder is ${name}.`);
    const description = requireString(data, 'description', path);
    const metadata = (data['metadata'] ?? {}) as Record<string, unknown>;
    const workflowVersion = String(metadata['workflow-version'] ?? '');
    const ui = openAiInterface(root, name);
    const entry = catalog.skills[name];
    const row = readmeRows.get(name);
    if (entry === undefined || row === undefined || !requirements.has(name)) return null;

    const ownScenarios = `tests/${name}.md`;
    let scenarios: Scenario[];
    let scenarioFile: string | null;
    if (exists(root, ownScenarios)) {
      scenarios = parseScenarios(readText(root, ownScenarios), ownScenarios);
      scenarioFile = ownScenarios;
    } else {
      scenarios = workflowRows.filter((s) => invokedSkill(s.prompt, names) === name);
      scenarioFile = scenarios.length > 0 ? 'tests/workflows.md' : null;
    }

    const installs = alsoInstalls(requirements, name);
    const readmeInstalls = [...row.alsoInstalls].sort();
    if (readmeInstalls.join() !== [...installs].sort().join()) {
      problems.push(
        `README.md says ${name} also installs ${row.alsoInstalls.join(', ') || 'nothing'}, ` +
          `but install.py installs ${installs.join(', ') || 'nothing'}.`,
      );
    }
    return {
      name,
      title: ui.display_name,
      tagline: ui.short_description,
      description,
      skipWhen: skipSentence(description),
      codexPrompt: ui.default_prompt,
      workflowVersion,
      body,
      path,
      files: listFiles(root, `skills/${name}`),
      lines: text.split('\n').length - (text.endsWith('\n') ? 1 : 0),
      requires: [...(requirements.get(name) ?? [])],
      installs,
      requiredBy: names.filter((other) => requirements.get(other)?.includes(name)),
      readme: row,
      scenarios,
      scenarioFile,
      catalog: entry,
    };
  };

  // Catalog order first (it groups skills by job), then any skill the catalog does not know yet.
  const order = [...Object.keys(catalog.skills).filter((n) => nameSet.has(n)), ...names.filter((n) => !(n in catalog.skills))];
  const skills = order.map(build).filter((skill): skill is Skill => skill !== null);
  const byName = new Map(skills.map((skill) => [skill.name, skill]));

  const versions = new Set(skills.map((skill) => skill.workflowVersion));
  if (versions.size !== 1) problems.push(`Skills disagree on workflow-version: ${[...versions].join(', ')}.`);

  return {
    root,
    skills,
    byName,
    jobs: catalog.jobs.map((job) => ({ ...job, skills: skills.filter((s) => s.catalog.job === job.id) })),
    reach: catalog.reach,
    stoppingPoints: catalog.stoppingPoints,
    readme,
    requirements,
    workflowVersion: [...versions][0] ?? '',
    problems,
  };
}

let cached: Repository | undefined;

/**
 * The repository as the site sees it. Builds fail when the site and repository disagree, so a
 * changed skill can't ship with stale claims; set CODEPAIL_ALLOW_STALE=1 to preview anyway.
 * The dev server rereads the repository on every request so edits show up immediately.
 */
export function getRepository(): Repository {
  const dev = Boolean(import.meta.env?.DEV) && process.env['VITEST'] === undefined;
  if (cached !== undefined && !dev) return cached;
  const repository = loadRepository();
  if (repository.problems.length > 0) {
    const message = `The website disagrees with the repository:\n${repository.problems.map((p) => `  - ${p}`).join('\n')}`;
    if (dev || process.env['CODEPAIL_ALLOW_STALE'] === '1') console.warn(message);
    else throw new Error(message);
  }
  cached = repository;
  return repository;
}
