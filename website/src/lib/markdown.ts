import path from 'node:path';
import { createMarkdownProcessor, type MarkdownHeading } from '@astrojs/markdown-remark';
import type { Element, Root } from 'hast';
import type { Root as MdastRoot } from 'mdast';
import GithubSlugger from 'github-slugger';
import { visit } from 'unist-util-visit';
import { sourceUrl } from '../site.ts';

/**
 * Renders Markdown from the repository (skill instructions, README cells, test scenarios) with
 * the same code highlighting as the rest of the site. Links between skills point at the skill
 * pages on this site, and links to other repository files point at GitHub, so nothing breaks
 * when a file is shown outside the repository.
 */
export interface RenderedMarkdown {
  html: string;
  headings: MarkdownHeading[];
}

export interface RenderOptions {
  /** Levels to add to each heading, so a file's # heading fits under the page's own headings. */
  headingOffset?: number;
  /**
   * In-page links of the rendered file that have a home on this site, by fragment. A README
   * section shown on /install links to #compatibility, which the site maps to /install#compatibility.
   */
  anchors?: Readonly<Record<string, string>>;
  /** Give shell code blocks a copy button. For README steps, not for a skill's instructions. */
  copyShell?: boolean;
  /**
   * Prefix for heading ids, for pages that show several documents with the same headings, such
   * as two reports that both have a "Cause" section.
   */
  idPrefix?: string;
  /**
   * Pass raw HTML in the Markdown through to the page (the default, for the project's own files).
   * Recorded agent runs quote logs and other people's text, so they set this to false and any
   * HTML in them shows as text.
   */
  rawHtml?: boolean;
}

interface PluginOptions extends Required<RenderOptions> {
  /** Repository path of the file being rendered, such as skills/ci/SKILL.md. */
  file: string;
  skillNames: ReadonlySet<string>;
}

const SHELL = new Set(['sh', 'shell', 'bash', 'zsh', 'console']);

const SCHEME = /^([a-z][a-z0-9+.-]*):/i;
const SAFE_SCHEMES = new Set(['http', 'https', 'mailto']);

/**
 * Where a link in a repository file should point on the website. Paths resolve the way GitHub
 * resolves them: relative to the file, or to the repository root when they start with /.
 */
export function resolveRepoLink(
  href: string,
  file: string,
  skillNames: ReadonlySet<string>,
  anchors: Readonly<Record<string, string>> = {},
): string {
  const scheme = SCHEME.exec(href)?.[1]?.toLowerCase();
  if (scheme !== undefined) {
    if (!SAFE_SCHEMES.has(scheme)) throw new Error(`${file} has a ${scheme}: link, which the website doesn't show: ${href}`);
    return href;
  }
  if (href.startsWith('//')) return `https:${href}`;
  if (href.startsWith('#')) {
    const mapped = anchors[href.slice(1)];
    if (mapped !== undefined) return mapped;
    // A skill page shows the whole SKILL.md, so its own anchors work in place. Other files are
    // shown in parts, so their anchors point at the file on GitHub.
    return /^skills\/[a-z0-9-]+\/SKILL\.md$/.test(file) ? href : `${sourceUrl(file)}${href}`;
  }
  const [target = '', fragment] = href.split('#', 2);
  const resolved = target.startsWith('/')
    ? path.posix.normalize(target.slice(1))
    : path.posix.normalize(path.posix.join(path.posix.dirname(file), target));
  const skill = /^skills\/([a-z0-9-]+)\/SKILL\.md$/.exec(resolved)?.[1];
  if (skill !== undefined && skillNames.has(skill)) {
    return `/skills/${skill}${fragment ? `#${fragment}` : ''}`;
  }
  if (resolved.startsWith('..')) {
    throw new Error(`${file} links outside the repository: ${href}`);
  }
  const isFolder = target.endsWith('/');
  return `${sourceUrl(resolved, isFolder ? 'tree' : 'blob')}${fragment ? `#${fragment}` : ''}`;
}

function textOf(node: Element | Root): string {
  let text = '';
  visit(node, 'text', (child) => {
    text += child.value;
  });
  return text;
}

/**
 * Wrap a highlighted shell block the way CopyCommand does, with a button the copy script shows. The
 * block's code element is what the script selects when the clipboard is unavailable.
 */
function copyable(pre: Element): Element {
  const command = textOf(pre).replace(/\n+$/, '');
  const code = pre.children.find((child): child is Element => child.type === 'element' && child.tagName === 'code');
  if (code === undefined) throw new Error('A highlighted shell block has no code element to copy.');
  code.properties['dataCopyText'] = '';
  return {
    type: 'element',
    tagName: 'div',
    properties: { className: ['command'], dataCommand: '' },
    children: [
      pre,
      {
        type: 'element',
        tagName: 'button',
        properties: {
          type: 'button',
          className: ['copy-button'],
          dataCopy: command,
          ariaLabel: command.includes('\n') ? 'Copy these commands' : 'Copy this command',
          hidden: true,
        },
        children: [{ type: 'text', value: 'Copy' }],
      },
    ],
  };
}

/**
 * Wrap a table so it scrolls sideways on small screens, labelled by its column headings. Labels
 * must be unique on a page, so a repeated one gets a number. The count is per rendered document:
 * a page that renders several documents relies on their tables having different headings, which
 * the axe checks in the browser tests confirm.
 */
function scrollable(table: Element, used: Map<string, number>): Element {
  const headings: string[] = [];
  visit(table, 'element', (cell: Element) => {
    if (cell.tagName === 'th' && headings.length < 4) headings.push(textOf(cell).trim());
  });
  const base = `Table: ${headings.join(', ')}`;
  const count = (used.get(base) ?? 0) + 1;
  used.set(base, count);
  return {
    type: 'element',
    tagName: 'div',
    properties: {
      className: ['table-scroll'],
      role: 'region',
      ariaLabel: count === 1 ? base : `${base} (${count})`,
      tabIndex: 0,
    },
    children: [table],
  };
}

/**
 * A Markdown table with an empty header row, such as | | |, is a list of name and value rows.
 * Drop the empty header and make each row's first cell its header, so the table has real headers.
 */
function nameValueTable(table: Element) {
  const head = table.children.find((child): child is Element => child.type === 'element' && child.tagName === 'thead');
  if (head === undefined || textOf(head).trim() !== '') return;
  table.children = table.children.filter((child) => child !== head);
  visit(table, 'element', (row: Element) => {
    if (row.tagName !== 'tr') return;
    const first = row.children.find((child): child is Element => child.type === 'element' && child.tagName === 'td');
    if (first !== undefined) {
      first.tagName = 'th';
      first.properties['scope'] = 'row';
    }
  });
}

function rehypeRepoLinks(options: PluginOptions) {
  return (tree: Root) => {
    visit(tree, 'element', (node: Element) => {
      if (node.tagName === 'table') nameValueTable(node);
    });
    if (options.idPrefix) {
      const slugger = new GithubSlugger();
      visit(tree, 'element', (node: Element) => {
        if (/^h[1-6]$/.test(node.tagName) && node.properties['id'] === undefined) {
          node.properties['id'] = `${options.idPrefix}${slugger.slug(textOf(node))}`;
        }
      });
    }
    const labels = new Map<string, number>();
    visit(tree, 'element', (node: Element, index, parent) => {
      if (node.tagName !== 'table' || parent === undefined || index === undefined) return;
      parent.children[index] = scrollable(node, labels);
      return 'skip';
    });
    if (options.copyShell) {
      visit(tree, 'element', (node: Element, index, parent) => {
        const language = node.properties['dataLanguage'];
        if (node.tagName !== 'pre' || typeof language !== 'string' || !SHELL.has(language)) return;
        if (parent === undefined || index === undefined) return;
        parent.children[index] = copyable(node);
        return 'skip';
      });
    }
    visit(tree, 'element', (node: Element) => {
      const level = /^h([1-6])$/.exec(node.tagName)?.[1];
      if (level !== undefined && options.headingOffset > 0) {
        node.tagName = `h${Math.min(6, Number(level) + options.headingOffset)}`;
        return;
      }
      if (node.tagName !== 'a') return;
      const href = node.properties['href'];
      if (typeof href !== 'string') return;
      const next = resolveRepoLink(href, options.file, options.skillNames, options.anchors);
      node.properties['href'] = next;
      if (/^https?:/.test(next) && !next.startsWith('https://codepail.dev')) {
        node.properties['rel'] = ['noopener'];
      }
    });
  };
}

/** Show raw HTML in the Markdown as text instead of passing it through to the page. */
function remarkHtmlAsText() {
  return (tree: MdastRoot) => {
    visit(tree, 'html', (node, index, parent) => {
      if (parent === undefined || index === undefined) return;
      parent.children[index] = { type: 'text', value: node.value };
    });
  };
}

/**
 * Shiki themes for code blocks. With defaultColor: false, Shiki writes both themes' colors as CSS
 * variables in style attributes, which is why the CSP in vercel.json allows style-src-attr
 * 'unsafe-inline' (and nothing inline in script-src or style-src).
 */
export const shikiConfig = {
  themes: { light: 'github-light', dark: 'github-dark' },
  defaultColor: false,
} as const;

const processors = new Map<string, Promise<Awaited<ReturnType<typeof createMarkdownProcessor>>>>();

function processorFor(options: PluginOptions) {
  // The link plugin needs the file's location, so each source file gets its own processor.
  const key = JSON.stringify({ ...options, skillNames: [...options.skillNames].sort() });
  let processor = processors.get(key);
  if (processor === undefined) {
    processor = createMarkdownProcessor({
      syntaxHighlight: 'shiki',
      shikiConfig,
      // Show the repository's text as written: no curly quotes or dashes it does not have.
      smartypants: false,
      remarkPlugins: options.rawHtml ? [] : [remarkHtmlAsText],
      rehypePlugins: [[rehypeRepoLinks, options]],
    });
    processors.set(key, processor);
  }
  return processor;
}

export async function renderMarkdown(
  markdown: string,
  file: string,
  skillNames: ReadonlySet<string>,
  options: RenderOptions = {},
): Promise<RenderedMarkdown> {
  const processor = await processorFor({
    file,
    skillNames,
    headingOffset: options.headingOffset ?? 0,
    anchors: options.anchors ?? {},
    copyShell: options.copyShell ?? false,
    idPrefix: options.idPrefix ?? '',
    rawHtml: options.rawHtml ?? true,
  });
  const { code, metadata } = await processor.render(markdown);
  return { html: code, headings: metadata.headings };
}

/** Render one table cell or other short fragment, without the wrapping paragraph. */
export async function renderInline(
  markdown: string,
  file: string,
  skillNames: ReadonlySet<string>,
  options: Pick<RenderOptions, 'anchors' | 'rawHtml'> = {},
): Promise<string> {
  const { html } = await renderMarkdown(markdown, file, skillNames, options);
  return html.replace(/^<p>([\s\S]*)<\/p>\s*$/, '$1');
}
