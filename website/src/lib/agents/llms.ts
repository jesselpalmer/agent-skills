import { partsOrder, stopWords, type NamedStop } from '../content.ts';
import type { Demos } from '../demos.ts';
import { INSTALLER_HEADING, installerCommand, readmeCommandLines } from '../readme-content.ts';
import type { Repository } from '../repo/index.ts';
import type { InvocationStyle } from '../repo/readme.ts';
import { capitalize, listJoin, numberWord } from '../text.ts';
import { changelogUrl, issueChooserUrl, markdownPath, releaseStatus, repoUrl, securityReportUrl, site } from '../../site.ts';
import { DISCOVERY_PATH } from './discovery.ts';

/**
 * /llms.txt, in the format llmstxt.org describes: the site's name, a summary, what an agent needs
 * before it reads further, then lists of links to the Markdown copy of each page. Everything in it
 * comes from the repository and the catalog, like the pages. llms-full.txt is made after the build
 * from the copies listed here outside the Optional section (lib/agents/copies.ts).
 */

const copy = (pathname: string) => new URL(markdownPath(pathname), site.url).href;

const STYLE: Readonly<Record<InvocationStyle, (agents: string) => string>> = {
  slash: (agents) => `type \`/name\` in ${agents}`,
  dollar: (agents) => `\`$name\` in ${agents}`,
  name: (agents) => `ask for the skill by name in ${agents}`,
};

export function llmsTxt(repo: Repository, runs: Demos): string {
  const count = repo.skills.length;
  const publishers = repo.skills.filter((skill) => skill.catalog.reach === 'publishes');
  const stop = (id: NamedStop) => stopWords(repo, id);
  const reachLabel = new Map(repo.reach.map((level) => [level.id, level.label]));
  const checked = repo.readme.compatibility.filter((row) => row.status === 'verified').map((row) => row.name);
  const calls = repo.readme.invocation.map((row) => STYLE[row.style](listJoin(row.agents)));
  const install = [...readmeCommandLines(INSTALLER_HEADING).slice(0, -1), installerCommand('--dry-run'), installerCommand()];
  const needOthers = repo.skills.filter((skill) => skill.installs.length > 0).length;

  const lines = [
    `# ${site.name}`,
    '',
    `> ${site.description}`,
    '',
    `${releaseStatus()} Each skill is a \`SKILL.md\` file in the open Agent Skills format, and \`install.py\`, one Python file, links the skills into each agent's skills folder. Made by ${site.author.name}.`,
    '',
    `Most agents install ${site.name} without Python: as a plugin in Claude Code, Codex and GitHub Copilot CLI, with \`gemini skills install\` in Gemini CLI, or with the skills CLI, which \`npx codepail\` runs for you. [Ways to install, by agent](${copy('/start')}#ways).`,
    '',
    'Or install from a clone with the Python installer. The dry run prints every link the installer would make and changes nothing:',
    '',
    '```sh',
    ...install,
    '```',
    '',
    `To run a skill, ${listJoin(calls)}. The skills were checked in ${listJoin(checked)}.`,
    '',
    `${capitalize(numberWord(publishers.length))} of the ${count} skills can push and merge when you run them by name and add no limits: ${listJoin(publishers.map((skill) => `\`${skill.name}\``))}. Add \`${stop('local-only')}\` or \`${stop('leave-open')}\` to the prompt to stop earlier.`,
    '',
    'Each link below is a page of this site as Markdown. The same page as HTML is at the same address without `.md`.',
    '',
    '## Docs',
    '',
    `- [Home](${copy('/')}): what ${site.name} is, how to install it, three recorded runs, the ${count} skills, where a run stops, and which agents were checked`,
    `- [Get started](${copy('/start')}): install and first run, the installer's options, what lands on disk, compatibility, updating and removing`,
    `- [Skills](${copy('/skills')}): all ${count} skills grouped by job, with how far each can reach`,
    `- [Trust and control](${copy('/trust')}): what a skill is, what each one can change, when a run merges, what the installer does, and how to report a problem`,
    '',
    '## Skills',
    '',
    ...partsOrder(repo).map((skill) => `- [${skill.name}](${copy(`/skills/${skill.name}`)}): ${skill.catalog.line} ${reachLabel.get(skill.catalog.reach) ?? ''}.`),
    '',
    '## Skills index',
    '',
    `- [Agent Skills discovery index](${new URL(DISCOVERY_PATH, site.url).href}): every skill as a \`.tar.gz\` with its SHA-256 digest, in the Agent Skills discovery format 0.2.0, which installers such as the skills CLI read (\`npx skills add ${site.url}\`). The skills CLI doesn't know which skills need others, and ${numberWord(needOthers)} of the ${count} do: install all of them, or each one a skill page lists under Install just this one.`,
    '',
    '## Optional',
    '',
    ...runs.demos.map((demo) => `- [Recorded run of ${demo.skill}: ${demo.title}](${copy(`/runs/${demo.id}`)}): every step of the run, the result, and what was not recorded`),
    `- [About](${copy('/about')}): who makes ${site.name}, the name, the license and credits`,
    `- [Everything in Docs and Skills, in one file](${new URL('/llms-full.txt', site.url).href})`,
    `- [Source on GitHub](${repoUrl}): the skills, the installer, the tests and this site`,
    `- [Changelog](${changelogUrl}): changes in each release, newest first, with each entry naming its skill`,
    `- [Report an issue](${issueChooserUrl}): issue forms for a bug, a skill misfire, an agent compatibility report or a request`,
    `- [Report a vulnerability](${securityReportUrl}): private reporting for security problems; never open a public issue for one`,
    '',
  ];
  return lines.join('\n');
}
