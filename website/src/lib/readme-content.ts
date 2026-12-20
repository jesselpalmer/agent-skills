import { getRepository } from './repo/index.ts';
import { readText } from './repo/files.ts';
import { readmeListItem, readmeParagraph, readmeSection, splitAtTable, withoutParagraphs } from './repo/readme.ts';
import { codeBlocks } from './repo/tables.ts';
import { renderInline, renderMarkdown } from './markdown.ts';

/**
 * README text the site shows word for word. Rendering it from the README, rather than restating
 * it, keeps install, uninstall and compatibility notes from drifting apart.
 */

/**
 * README headings that have a home on this site, by the id GitHub gives them. The install page
 * uses the same ids, so the README's own in-page links keep working when its text is shown here.
 */
export const readmeAnchors: Readonly<Record<string, string>> = {
  install: '/start#install',
  'install-with-the-skills-cli': '/start#install-with-the-skills-cli',
  uninstall: '/start#uninstall',
  'claude-apps-and-cloud-sessions': '/start#claude-apps-and-cloud-sessions',
  compatibility: '/start#compatibility',
};

function source() {
  const repo = getRepository();
  return {
    readme: readText(repo.root, 'README.md'),
    names: new Set(repo.skills.map((skill) => skill.name)),
  };
}

async function render(markdown: string, headingOffset = 1): Promise<string> {
  const { names } = source();
  const { html } = await renderMarkdown(markdown, 'README.md', names, {
    headingOffset,
    anchors: readmeAnchors,
    copyShell: true,
  });
  return html;
}

/**
 * A README section, or only its text before the first subsection. `omit` leaves out paragraphs,
 * by their opening words, that the page shows somewhere else.
 */
export function readmeHtml(heading: string, options: { subsections?: boolean; omit?: readonly string[] } = {}): Promise<string> {
  const { omit = [], ...sectionOptions } = options;
  const section = readmeSection(source().readme, heading, sectionOptions);
  return render(omit.length > 0 ? withoutParagraphs(section, omit) : section);
}

/** A README section's text before and after its table, for pages that build the table themselves. */
export async function readmeAroundTable(heading: string): Promise<{ before: string; after: string }> {
  const { before, after } = splitAtTable(readmeSection(source().readme, heading, { subsections: false }));
  return { before: await render(before), after: await render(after) };
}

/** One README paragraph, found by its opening words. */
export function readmeParagraphHtml(start: string): Promise<string> {
  return render(readmeParagraph(source().readme, start));
}

/** One README paragraph without its wrapping <p>, for use inside other markup. */
export function readmeSentenceHtml(start: string): Promise<string> {
  const { readme, names } = source();
  return renderInline(readmeParagraph(readme, start), 'README.md', names, { anchors: readmeAnchors });
}

/** One bulleted note from a README section, found by its bold lead. */
export function readmeListItemHtml(heading: string, lead: string): Promise<string> {
  return render(readmeListItem(readmeSection(source().readme, heading), lead));
}

/** The README's warning about full delivery, as a blockquote's text. */
export function deliveryWarningHtml(): Promise<string> {
  const quote = readmeParagraph(source().readme, '> **Full delivery');
  return render(quote.replace(/^> ?/gm, ''));
}

/** The commands in the README's first shell block under a heading, one per line. */
export function readmeCommandLines(heading: string): string[] {
  const block = codeBlocks(readmeSection(source().readme, heading, { subsections: false })).find((b) => b.lang === 'sh');
  if (block === undefined) throw new Error(`README.md has no sh block under "${heading}" for the website to show.`);
  const lines = block.code.split('\n').map((line) => line.trim()).filter(Boolean);
  if (lines.length === 0) throw new Error(`The sh block under "${heading}" in README.md is empty.`);
  if (lines.some((line) => line.startsWith('#') || line.endsWith('\\'))) {
    throw new Error(`The sh block under "${heading}" has comments or continued lines, so the site can't show it line by line.`);
  }
  return lines;
}

/**
 * The installer run as the README runs it, with skill names or options added, such as
 * `python3 install.py --dry-run`. The README's install block ends with that command and documents
 * adding names and options to it, so the build stops if the block ends any other way: the site
 * never shows an invocation the README has dropped.
 */
export function installerCommand(...args: string[]): string {
  const last = readmeCommandLines('Install').at(-1);
  if (last !== INSTALLER) {
    throw new Error(`README.md's install block should end with "${INSTALLER}" so the site can add skill names and options to it. It ends with "${last}".`);
  }
  return [INSTALLER, ...args].join(' ');
}

const INSTALLER = 'python3 install.py';
