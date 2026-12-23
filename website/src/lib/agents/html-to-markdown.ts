import type { Element, ElementContent, Root, RootContent } from 'hast';

/**
 * A built page as GitHub-flavored Markdown, for agents. It converts the page's <main>, the same
 * HTML a reader gets, so the Markdown copy says what the page says and can't drift from it. What
 * only works on screen is left out: buttons, form controls (the agent and reach switches),
 * drawings, navigation, anything hidden from assistive technology, and any element marked
 * data-md="skip". Links to pages that have a Markdown copy lead to that copy.
 *
 * The markup is the site's own, so a few of its classes get their own treatment: a `.label` is
 * bold, some asides go in parentheses, `.cmd-line`s are the lines of a shell block, a `.listing` is
 * lines of a file, and the head of a recorded-output block says whose output it is. An element
 * marked data-md="h3" (or another level) becomes a heading, such as each row of the parts list.
 */

export interface MarkdownContext {
  /** The page's canonical URL. Links resolve against it. */
  readonly page: URL;
  /** The path of a page's Markdown copy, by the page's path, or undefined when it has none. */
  readonly twin: (pathname: string) => string | undefined;
}

type Block =
  | { readonly kind: 'paragraph'; readonly text: string }
  | { readonly kind: 'heading'; readonly level: number; readonly text: string }
  | { readonly kind: 'list'; readonly ordered: boolean; readonly start: number; readonly items: readonly (readonly Block[])[] }
  | { readonly kind: 'code'; readonly lang: string; readonly text: string }
  | { readonly kind: 'quote'; readonly blocks: readonly Block[] }
  | { readonly kind: 'table'; readonly header: readonly string[]; readonly rows: readonly (readonly string[])[] }
  | { readonly kind: 'rule' };

interface State {
  readonly ctx: MarkdownContext;
  /** Inside bold text, where a label must not open bold again. */
  readonly bold: boolean;
}

/** Elements that only work on screen or hold no text to read. */
const SKIP_TAGS = new Set(['script', 'style', 'template', 'noscript', 'svg', 'canvas', 'iframe', 'object', 'button', 'input', 'select', 'textarea', 'fieldset', 'nav', 'dialog']);

const BLOCK_TAGS = new Set([
  'address', 'article', 'aside', 'blockquote', 'caption', 'dd', 'details', 'div', 'dl', 'dt', 'figcaption', 'figure', 'footer', 'form',
  'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'header', 'hgroup', 'hr', 'li', 'main', 'menu', 'ol', 'p', 'pre', 'section', 'summary', 'table',
  'tbody', 'td', 'tfoot', 'th', 'thead', 'tr', 'ul',
]);

/** Classes shown in bold: labels, and the short name of each step in a recorded run. */
const BOLD_CLASSES = ['label', 'step-say'];

/**
 * Text that sits apart on screen and needs punctuation in Markdown: asides in parentheses (a reach
 * level, where a phrase comes from, where a step runs, a job's question) and a colon after the
 * name of a group of table rows.
 */
const PUNCTUATED: Readonly<Record<string, readonly [string, string]>> = {
  'c-reach': ['(', ')'],
  'sp-rel-reach': ['(', ')'],
  'sp-src': ['(', ')'],
  'proc-where': ['(', ')'],
  'group-q': ['(', ')'],
  'tbl-group-name': ['', ':'],
};

/** Separators hidden from screen readers between links, such as the dot in "A · B", kept as text. */
const SEPARATOR = /^[·/|]$/;

function classes(el: Element): string[] {
  const value = el.properties['className'];
  return Array.isArray(value) ? value.map(String) : [];
}

function hasClass(el: Element, name: string): boolean {
  return classes(el).includes(name);
}

function isElement(node: RootContent | ElementContent | Root): node is Element {
  return node.type === 'element';
}

/** Whether the element is hidden from assistive technology. */
function ariaHidden(el: Element): boolean {
  return el.properties['ariaHidden'] === 'true';
}

function skipped(el: Element): boolean {
  if (SKIP_TAGS.has(el.tagName)) return true;
  if (el.properties['dataMd'] === 'skip') return true;
  const hidden = el.properties['hidden'];
  return hidden !== undefined && hidden !== false && hidden !== null;
}

/** The text of an element as it reads, without what is skipped or hidden from screen readers. */
function plainText(nodes: readonly ElementContent[]): string {
  let text = '';
  for (const node of nodes) {
    if (node.type === 'text') text += node.value;
    else if (isElement(node) && !skipped(node) && !ariaHidden(node)) text += plainText(node.children);
  }
  return text;
}

/**
 * The text of preformatted content. A `.cmd-line` is one line of a shell block, a `.lt` one line of
 * a file listing. A shell line may hold its own newline; the rest of the markup has none between lines.
 */
function preText(nodes: readonly ElementContent[]): string {
  let text = '';
  for (const node of nodes) {
    if (node.type === 'text') text += node.value;
    else if (isElement(node) && !skipped(node) && !ariaHidden(node)) {
      if (node.tagName === 'br') text += '\n';
      else {
        text += preText(node.children);
        if ((hasClass(node, 'cmd-line') && !text.endsWith('\n')) || hasClass(node, 'lt')) text += '\n';
      }
    }
  }
  return text;
}

/** Whitespace as HTML shows it: any run of it, non-breaking spaces included, is one space. */
const collapse = (text: string) => text.replace(/\s+/g, ' ');

/**
 * Markdown characters in running text, escaped so they read as written, and an "&" that would
 * otherwise start a character reference such as &copy;.
 */
function escapeText(text: string): string {
  return text.replace(/[\\`*_[\]<]/g, '\\$&').replace(/&(?=#?[0-9A-Za-z]+;)/g, '\\&');
}

/** A code span that holds its text whatever backticks it contains. */
function codeSpan(text: string): string {
  const content = collapse(text).trim();
  if (content === '') return '';
  const longest = Math.max(0, ...[...content.matchAll(/`+/g)].map((run) => run[0].length));
  const fence = '`'.repeat(longest + 1);
  const pad = content.startsWith('`') || content.endsWith('`') ? ' ' : '';
  return `${fence}${pad}${content}${pad}${fence}`;
}

/** Wrap text in a marker such as ** without taking in the spaces at its ends. */
function wrap(text: string, marker: string): string {
  const match = /^(\s*)([\s\S]*?)(\s*)$/.exec(text);
  const [, before = '', inner = '', after = ''] = match ?? [];
  return inner === '' ? text : `${before}${marker}${inner}${marker}${after}`;
}

/**
 * Where a link should lead in the Markdown, as an absolute URL so it works wherever the text is
 * read, llms-full.txt included: a page's Markdown copy, with the same fragment, or the same URL.
 * A link within the page leads to the same place in its copy.
 */
function linkTarget(href: string, state: State): string {
  const { page, twin } = state.ctx;
  const url = new URL(href, page);
  if (url.origin !== page.origin) return url.href;
  const copy = twin(url.pathname);
  return copy === undefined ? url.href : `${new URL(copy, page.origin).href}${url.hash}`;
}

/** Inline Markdown for a run of nodes. Adjacent elements laid out apart on screen get a space between them. */
function inline(nodes: readonly ElementContent[], state: State): string {
  let out = '';
  let lastWasElement = false;
  for (const node of nodes) {
    if (node.type === 'text') {
      out += escapeText(collapse(node.value));
      lastWasElement = false;
      continue;
    }
    if (!isElement(node)) continue;
    const piece = inlineElement(node, state);
    if (piece === '') continue;
    if (lastWasElement && /\S$/.test(out) && /^\S/.test(piece) && !/^[,.;:!?)\]}\u201d\u2019]/.test(piece) && !/[([{\u201c\u2018]$/.test(out)) {
      out += ' ';
    }
    out += piece;
    lastWasElement = true;
  }
  return out;
}

function inlineElement(el: Element, state: State): string {
  if (skipped(el)) return '';
  if (ariaHidden(el)) {
    const text = plainText(el.children).trim() || preText(el.children).trim();
    return SEPARATOR.test(text) ? ` ${text} ` : '';
  }
  if (BLOCK_TAGS.has(el.tagName)) return flatten(blocks(el.children, state));
  switch (el.tagName) {
    case 'br':
      return '\\\n';
    case 'wbr':
      return '';
    case 'code':
    case 'kbd':
    case 'samp':
      return codeSpan(plainText(el.children));
    case 'img': {
      const alt = el.properties['alt'];
      const src = el.properties['src'];
      if (typeof alt !== 'string' || alt.trim() === '' || typeof src !== 'string') return '';
      return `![${escapeText(collapse(alt).trim())}](${new URL(src, state.ctx.page).href})`;
    }
    case 'a': {
      const text = inline(el.children, state);
      const href = el.properties['href'];
      if (text.trim() === '' || typeof href !== 'string') return text;
      const target = linkTarget(href, state);
      return text.replace(/^(\s*)([\s\S]*?)(\s*)$/, (_, before: string, inner: string, after: string) => `${before}[${inner}](${target})${after}`);
    }
    case 'b':
    case 'strong':
      return state.bold ? inline(el.children, state) : wrap(inline(el.children, { ...state, bold: true }), '**');
    case 'em':
    case 'i':
      return wrap(inline(el.children, state), '_');
    default:
      return styled(el, state);
  }
}

/** An element's inline content, in bold or in parentheses where its class says so. */
function styled(el: Element, state: State): string {
  if (!state.bold && BOLD_CLASSES.some((name) => hasClass(el, name))) return wrap(inline(el.children, { ...state, bold: true }), '**');
  const text = inline(el.children, state);
  const marks = classes(el).map((name) => PUNCTUATED[name]).find((pair) => pair !== undefined);
  return marks !== undefined && text.trim() !== '' ? text.replace(/^(\s*)([\s\S]*?)(\s*)$/, (_, before: string, inner: string, after: string) => `${before}${marks[0]}${inner}${marks[1]}${after}`) : text;
}

/** Blocks as one line of text, for a table cell or a summary. */
function flatten(list: readonly Block[]): string {
  return list
    .map((block) => {
      switch (block.kind) {
        case 'paragraph':
        case 'heading':
          return block.text;
        case 'list':
          return block.items.map((item) => flatten(item)).join('; ');
        case 'code':
          return codeSpan(block.text);
        case 'quote':
          return flatten(block.blocks);
        case 'table':
          return [block.header, ...block.rows].map((row) => row.join(', ')).join('; ');
        case 'rule':
          return '';
      }
    })
    .filter((text) => text.trim() !== '')
    .join(' ');
}

const tidy = (text: string) => text.replace(/[ \t]+/g, ' ').replace(/ ?\\\n ?/g, '\\\n').trim().replace(/\\$/, '').trim();

function paragraph(text: string): Block[] {
  const clean = tidy(text);
  return clean === '' ? [] : [{ kind: 'paragraph', text: clean }];
}

/** Blocks for a run of nodes: block elements as they are, and the inline content between them as paragraphs. */
function blocks(nodes: readonly ElementContent[], state: State): Block[] {
  const out: Block[] = [];
  let pending: ElementContent[] = [];
  const flush = () => {
    out.push(...paragraph(inline(pending, state)));
    pending = [];
  };
  for (const node of nodes) {
    if (isElement(node) && BLOCK_TAGS.has(node.tagName) && !skipped(node) && !ariaHidden(node)) {
      flush();
      out.push(...block(node, state));
    } else if (node.type === 'text' || isElement(node)) {
      pending.push(node);
    }
  }
  flush();
  return out;
}

function children(el: Element, tag: string): Element[] {
  return el.children.filter((child): child is Element => isElement(child) && child.tagName === tag);
}

function block(el: Element, state: State): Block[] {
  if (hasClass(el, 'listing')) {
    return [{ kind: 'code', lang: 'markdown', text: preText(el.children).replace(/\u00a0/g, '').replace(/\n$/, '') }];
  }
  if (hasClass(el, 'block-head')) return blockHead(el, state);
  const level = /^h([1-6])$/.exec(String(el.properties['dataMd'] ?? ''))?.[1];
  if (level !== undefined) {
    const text = tidy(inline(el.children, { ...state, bold: true })).replace(/\\\n/g, ' ');
    return text === '' ? [] : [{ kind: 'heading', level: Number(level), text }];
  }
  switch (el.tagName) {
    case 'h1':
    case 'h2':
    case 'h3':
    case 'h4':
    case 'h5':
    case 'h6': {
      const text = tidy(inline(el.children, { ...state, bold: true })).replace(/\\\n/g, ' ');
      return text === '' ? [] : [{ kind: 'heading', level: Number(el.tagName.slice(1)), text }];
    }
    case 'p':
    case 'summary':
    case 'figcaption':
    case 'caption':
    case 'dt':
      return paragraph(styled(el, state));
    case 'pre':
      return preBlock(el);
    case 'ul':
    case 'ol':
    case 'menu': {
      const items = children(el, 'li').filter((li) => !skipped(li) && !ariaHidden(li)).map((li) => blocks(li.children, state)).filter((item) => item.length > 0);
      if (items.length === 0) return [];
      const start = Number(el.properties['start'] ?? 1);
      return [{ kind: 'list', ordered: el.tagName === 'ol', start: Number.isInteger(start) ? start : 1, items }];
    }
    case 'blockquote': {
      const inner = blocks(el.children, state);
      return inner.length === 0 ? [] : [{ kind: 'quote', blocks: inner }];
    }
    case 'dl':
      return definitions(el, state);
    case 'table':
      return table(el, state);
    case 'hr':
      return [{ kind: 'rule' }];
    default:
      return blocks(el.children, state);
  }
}

/** The language a code block names in its class, or what kind of block the site's markup says it is. */
function preBlock(el: Element): Block[] {
  const code = el.children.find((child): child is Element => isElement(child) && child.tagName === 'code');
  const language = (code === undefined ? [] : classes(code)).find((name) => name.startsWith('language-'))?.slice('language-'.length);
  // The site marks each command with a "$ " (.ps) or puts each on a .cmd-line.
  const isShell = /"(cmd-line|ps)"/.test(JSON.stringify(el));
  const text = preText(el.children).replace(/\n$/, '');
  if (text.trim() === '') return [];
  return [{ kind: 'code', lang: language ?? (isShell ? 'sh' : 'text'), text }];
}

/**
 * The head row of a block on the site. A shell block's head that says only "Terminal" adds nothing
 * to a sh code block, so it is left out; one that says more ("Terminal, in your clone") is kept. A
 * recorded-output block's head names the command or the file.
 */
function blockHead(el: Element, state: State): Block[] {
  const command = el.children.find((child): child is Element => isElement(child) && hasClass(child, 'block-cmd'));
  if (command !== undefined) return paragraph(`Output of ${codeSpan(plainText(command.children))}:`);
  const text = tidy(inline(el.children, state));
  return text === '' || text === '**Terminal**' ? [] : paragraph(text);
}

/** A description list as "**Term:** text", or the term on its own line when the description has more than one block. */
function definitions(el: Element, state: State): Block[] {
  const items = el.children.flatMap((child) => (isElement(child) && child.tagName === 'div' && !skipped(child) ? child.children : [child]));
  const out: Block[] = [];
  let term: string | null = null;
  for (const item of items) {
    if (!isElement(item) || skipped(item) || ariaHidden(item)) continue;
    if (item.tagName === 'dt') {
      if (term !== null) out.push(...paragraph(wrap(term, '**')));
      term = tidy(inline(item.children, { ...state, bold: true }));
    } else if (item.tagName === 'dd') {
      const body = blocks(item.children, state);
      const first = body[0];
      if (term !== null && body.length === 1 && first?.kind === 'paragraph') {
        out.push(...paragraph(`**${term.replace(/[.:]$/, '')}:** ${first.text}`));
      } else {
        if (term !== null) out.push(...paragraph(`**${term}**`));
        out.push(...body);
      }
      term = null;
    }
  }
  if (term !== null) out.push(...paragraph(`**${term}**`));
  return out;
}

function table(el: Element, state: State): Block[] {
  const out: Block[] = [];
  const caption = children(el, 'caption')[0];
  if (caption !== undefined) out.push(...paragraph(inline(caption.children, state)));
  const groups = el.children.filter((child): child is Element => isElement(child) && ['thead', 'tbody', 'tfoot'].includes(child.tagName));
  const rowsOf = (parent: Element) => children(parent, 'tr').filter((tr) => !skipped(tr));
  const head = groups.find((group) => group.tagName === 'thead');
  const bodyRows = [...children(el, 'tr'), ...groups.filter((group) => group.tagName !== 'thead').flatMap(rowsOf)];
  const cellsOf = (tr: Element) =>
    tr.children
      .filter((child): child is Element => isElement(child) && (child.tagName === 'td' || child.tagName === 'th'))
      .map((cell) => ({ text: tidy(flatten(blocks(cell.children, state))).replace(/\\\n/g, ' ').replace(/\|/g, '\\|'), span: Number(cell.properties['colSpan'] ?? 1) }));
  const headRows = head === undefined ? [] : rowsOf(head);
  const header = headRows[0] === undefined ? [] : cellsOf(headRows[0]).map((cell) => cell.text);
  const rows = bodyRows.map((tr) => {
    const cells = cellsOf(tr);
    // A row that spans the table, such as a group's name, takes the first column in bold.
    if (cells.length === 1 && (cells[0]?.span ?? 1) > 1) return [wrap(cells[0]?.text ?? '', '**')];
    return cells.map((cell) => cell.text);
  });
  const width = Math.max(header.length, ...rows.map((row) => row.length));
  if (width === 0) return out;
  const pad = (row: readonly string[]) => [...row, ...Array.from({ length: width - row.length }, () => '')];
  out.push({ kind: 'table', header: pad(header.length > 0 ? header : Array.from({ length: width }, () => '')), rows: rows.map(pad) });
  return out;
}

/** Characters that would start a heading, list, quote, rule or fence at the start of a paragraph, escaped. */
function escapeStart(text: string): string {
  if (/^(#{1,6}(\s|$)|>|[-+*](\s|$)|=+\s*$|-{3,}\s*$|~{3,})/.test(text)) return `\\${text}`;
  return text.replace(/^(\d+)([.)])(\s|$)/, '$1\\$2$3');
}

/**
 * A backtick fence longer than any run of three or more backticks that starts a line of the text
 * (after up to three spaces, as CommonMark allows), so no line inside can close it.
 */
function fence(text: string): string {
  const longest = Math.max(0, ...[...text.matchAll(/^ {0,3}(`{3,})/gm)].map((run) => run[1]?.length ?? 0));
  return '`'.repeat(Math.max(3, longest + 1));
}

function serialize(list: readonly Block[]): string[] {
  const out: string[] = [];
  list.forEach((item, i) => {
    if (i > 0) out.push('');
    out.push(...serializeBlock(item));
  });
  return out;
}

function serializeBlock(item: Block): string[] {
  switch (item.kind) {
    case 'paragraph':
      return escapeStart(item.text).split('\n');
    case 'heading':
      return [`${'#'.repeat(item.level)} ${item.text}`];
    case 'code': {
      const marks = fence(item.text);
      return [`${marks}${item.lang}`, ...item.text.split('\n'), marks];
    }
    case 'quote':
      return serialize(item.blocks).map((line) => (line === '' ? '>' : `> ${line}`));
    case 'rule':
      return ['---'];
    case 'table': {
      const row = (cells: readonly string[]) => `| ${cells.join(' | ')} |`;
      return [row(item.header), row(item.header.map(() => '---')), ...item.rows.map(row)];
    }
    case 'list': {
      const loose = item.items.some((entry) => entry.length > 1);
      const out: string[] = [];
      item.items.forEach((entry, i) => {
        const marker = item.ordered ? `${item.start + i}.` : '-';
        const indent = ' '.repeat(marker.length + 1);
        if (i > 0 && loose) out.push('');
        serialize(entry).forEach((line, j) => out.push(j === 0 ? `${marker} ${line}` : line === '' ? '' : `${indent}${line}`));
      });
      return out;
    }
  }
}

function findMain(node: Root | Element): Element | null {
  for (const child of node.children) {
    if (!isElement(child)) continue;
    if (child.tagName === 'main') return child;
    const found = findMain(child);
    if (found !== null) return found;
  }
  return null;
}

/** The page's <main> as Markdown, ending with a newline. */
export function pageMarkdown(tree: Root, ctx: MarkdownContext): string {
  const main = findMain(tree);
  if (main === null) throw new Error(`${ctx.page.pathname}: the page has no <main> to convert to Markdown.`);
  return `${serialize(blocks(main.children, { ctx, bold: false })).join('\n')}\n`;
}
