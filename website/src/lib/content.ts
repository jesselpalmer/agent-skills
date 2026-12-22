import GithubSlugger from 'github-slugger';
import { countWords, type Repository, type Skill } from './repo/index.ts';
import { listFiles, readText } from './repo/files.ts';
import { sourceUrl } from '../site.ts';

/**
 * Site wording derived from the repository and the catalog, in one place so every page says it
 * the same way.
 */

/** "ci Diagnose x" as the skill and the rest: { skill: 'ci', text: 'Diagnose x' }. */
export function splitPrompt(prompt: string): { skill: string; text: string } {
  const space = prompt.indexOf(' ');
  return space === -1 ? { skill: prompt, text: '' } : { skill: prompt.slice(0, space), text: prompt.slice(space + 1) };
}

/**
 * The phrases that stop a run before it merges: every stopping point's words, and the other ways
 * of saying them, from the stopping points that go through fewer stages than the full run.
 */
export function stopPhrases(repo: Repository): string[] {
  const full = repo.stages.length;
  return repo.stoppingPoints
    .filter((point) => point.stages < full)
    .flatMap((point) => [...point.say, ...(point.alsoSaidAs ?? [])].map((p) => p.phrase));
}

/**
 * Whether a prompt carries words that stop a run before it merges. Case is ignored, and up to two
 * words may stand between a phrase's words, so "leave the PR open" says "leave open".
 */
export function carriesStop(prompt: string, phrases: readonly string[]): boolean {
  const text = prompt.toLowerCase().replace(/-/g, ' ');
  return phrases.some((phrase) => {
    const words = phrase.toLowerCase().replace(/-/g, ' ').split(/\s+/).filter(Boolean);
    const pattern = words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join(String.raw`(?:\s+\S+){0,2}\s+`);
    return new RegExp(String.raw`(?:^|\W)${pattern}(?:\W|$)`).test(text);
  });
}

/**
 * The prompt offered beside a skill: its first example, except that a skill that can push and
 * merge always gets an example that stops earlier. Its examples come from the README, its tests
 * and its catalog entry, each checked against its file.
 */
export function tryPrompt(repo: Repository, skill: Skill): { skill: string; text: string } {
  const examples = skill.catalog.examples.map((example) => example.prompt);
  const phrases = stopPhrases(repo);
  const prompt = skill.catalog.reach === 'publishes' ? examples.find((example) => carriesStop(example, phrases)) : examples[0];
  if (prompt === undefined) {
    throw new Error(
      skill.catalog.reach === 'publishes'
        ? `skills.yaml skills.${skill.name}: it can push and merge, so it needs an example that stops earlier, with one of: ${phrases.join(', ')}.`
        : `skills.yaml skills.${skill.name}: no examples.`,
    );
  }
  return splitPrompt(prompt);
}

/** The merge rules' section in its file on GitHub, pinned to the commit the site describes. */
export function mergeRulesUrl(repo: Repository): string {
  const { source, heading } = repo.mergeRules;
  return `${sourceUrl(source)}#${new GithubSlugger().slug(heading)}`;
}

/** Every skill in parts-list order: by job, then as the job lists them. */
export function partsOrder(repo: Repository): Skill[] {
  return repo.jobs.flatMap((job) => [...job.skills]);
}

/** Where the Agent Skills specification says what an agent loads at startup and what it reads later. */
export const LOADING_SOURCE = { title: 'Agent Skills specification, Progressive disclosure', url: 'https://agentskills.io/specification#progressive-disclosure' } as const;

/** Words in every skill's description, which is what an agent loads at startup with the names. */
export function startupWords(repo: Repository): number {
  return repo.skills.reduce((sum, skill) => sum + countWords(skill.description), 0);
}

/** A skill's example prompts, each once, in catalog order (the README's first), each starting with the skill's name. */
export function examplePrompts(skill: Skill): string[] {
  return [...new Set([skill.readme.example, ...skill.catalog.examples.map((example) => example.prompt)])];
}

/**
 * A phrase's source: the skill's own SKILL.md, the README or a test scenario in tests/, each with
 * the short tag shown beside the phrase and its link, or a described kind of request, which has
 * no file.
 */
export type PhraseSource =
  | { readonly kind: 'skill'; readonly tag: 'SKILL.md'; readonly url: string }
  | { readonly kind: 'readme'; readonly tag: 'README'; readonly url: string }
  | { readonly kind: 'test'; readonly tag: string; readonly url: string }
  | { readonly kind: 'described'; readonly tag: 'described'; readonly url: null };

/**
 * Where a phrase's wording comes from, as the short tag beside it: a file ("SKILL.md" for the
 * skill's own, "README", or a test file's path) with its link, or "described" for a kind of
 * request with no set wording. Any other file stops the build, since the pages have no words for
 * it.
 */
export function phraseSource(skill: Skill, modifier: Skill['catalog']['modifiers'][number]): PhraseSource {
  if (modifier.sayIsVerbatim === false) return { kind: 'described', tag: 'described', url: null };
  const file = modifier.sayIn ?? modifier.evidence.source;
  if (file === skill.path) return { kind: 'skill', tag: 'SKILL.md', url: sourceUrl(file) };
  if (file === 'README.md') return { kind: 'readme', tag: 'README', url: sourceUrl(file) };
  if (file.startsWith('tests/')) return { kind: 'test', tag: file, url: sourceUrl(file) };
  throw new Error(`${skill.name}: the phrase "${modifier.say}" is quoted from ${file}. The site can name only the skill's own SKILL.md, the README or a file in tests/ as a phrase's source.`);
}

/** Tests in the repository's Python suite: each `def test_` in tests/*.py, which is what unittest runs. */
export function testCount(repo: Repository): number {
  return listFiles(repo.root, 'tests')
    .filter((file) => file.endsWith('.py'))
    .reduce((sum, file) => sum + (readText(repo.root, `tests/${file}`).match(/^\s*def test_\w*\(/gm)?.length ?? 0), 0);
}

export interface HelperScript {
  readonly skill: Skill;
  readonly path: string;
  readonly lines: number;
  readonly docstring: string;
}

/**
 * Every script the skills carry, with the facts the Trust page states about them: the first line of
 * each docstring, that every program they start is git, that only one deletes a branch, with
 * `git branch -d`, and that only one creates a worktree. The build stops when one of these stops
 * holding, so the page's "the only code the skills carry" can't outlive a change to the skills.
 */
export function helperScripts(repo: Repository): { all: HelperScript[]; deletes: HelperScript; creates: HelperScript } {
  const problems: string[] = [];
  const deleting: HelperScript[] = [];
  const creating: HelperScript[] = [];
  const all = repo.skills.flatMap((skill) => skill.files.filter((file) => file.kind === 'script').map((file) => {
    const source = readText(repo.root, file.path);
    const docstring = /^"""(.+?)(?:"""|\n)/.exec(source)?.[1] ?? '';
    const runs = source.match(/\bsubprocess\./g)?.length ?? 0;
    // git is named in the call, or in a `command` list on the lines just before it.
    const direct = source.match(/subprocess\.run\(\s*\[\s*"git",/g)?.length ?? 0;
    const listed = source.match(/\bcommand = \["git",[^\n]*\]\n\s*done = subprocess\.run\(\s*command,/g)?.length ?? 0;
    const pipes = source.match(/\bsubprocess\.(?:PIPE|DEVNULL|CalledProcessError)\b/g)?.length ?? 0;
    if (docstring === '') problems.push(`${file.path}: it does not start with a docstring`);
    if (direct + listed + pipes !== runs) problems.push(`${file.path}: it may start a program other than git`);
    if (/\bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*)\b|\bshell=True\b|\bimport (?:socket|urllib|http|asyncio|pty|ctypes|importlib)\b|\bfrom (?:subprocess|os|urllib|http|asyncio) import\b/.test(source)) {
      problems.push(`${file.path}: it may start a program some other way, or use the network itself`);
    }
    const helper = { skill, path: file.path, lines: file.lines, docstring };
    if (source.includes('"branch", "-d"')) deleting.push(helper);
    if (source.includes('"worktree", "add"')) creating.push(helper);
    if (/"worktree", "remove"|"branch", "-D"|"push"|\brmtree\b|"reset"|"clean"/.test(source)) problems.push(`${file.path}: it can remove or push something the page does not mention`);
    return helper;
  }));
  const [deletes] = deleting;
  const [creates] = creating;
  if (deleting.length !== 1 || deletes === undefined) problems.push(`${deleting.length} scripts delete a branch with git branch -d`);
  if (creating.length !== 1 || creates === undefined) problems.push(`${creating.length} scripts create a worktree`);
  if (problems.length > 0 || deletes === undefined || creates === undefined) throw new Error(`The Trust page says otherwise about the skills' helper scripts: ${problems.join('; ')}.`);
  return { all, deletes, creates };
}

/**
 * The one phrase a list shows for a stopping point: the one its example prompt uses, as the home
 * page's selector shows it, or its first. Where the words depend on the skill, the point's note says so.
 */
export function stopPhrase(point: Repository['stoppingPoints'][number]): string {
  const phrase = (point.say.find((p) => point.example.prompt.toLowerCase().includes(p.phrase.toLowerCase())) ?? point.say[0])?.phrase;
  if (phrase === undefined) throw new Error(`skills.yaml: the stopping point ${point.id} has no words to say.`);
  return phrase;
}

/** The stopping points the site names in its own sentences: their words are the same for every skill, unlike review-only's. */
export type NamedStop = 'local-only' | 'leave-open';

/** A stopping point the site names, from skills.yaml. Throws if skills.yaml no longer has it. */
export function stoppingPoint(repo: Repository, id: NamedStop): Repository['stoppingPoints'][number] {
  const point = repo.stoppingPoints.find((p) => p.id === id);
  if (point === undefined) throw new Error(`skills.yaml has no ${id} stopping point, which the site names.`);
  return point;
}

/** The words that stop a run at a stopping point the site names, such as "local only". */
export function stopWords(repo: Repository, id: NamedStop): string {
  return stopPhrase(stoppingPoint(repo, id));
}
