/**
 * A small reader for the GitHub-flavored Markdown pipe tables in the README and the test scenario
 * files. Cells keep their Markdown so the site can render code spans and links the same way.
 */
export interface Table {
  header: string[];
  rows: string[][];
  /** The nearest heading above the table, without its #s. */
  section: string;
  /** 1-based line number of the header row. */
  line: number;
}

/**
 * Follows fenced code blocks line by line. Returns a function that says whether each line, fed in
 * order, belongs to a fenced block (fence lines included). As in CommonMark, a fence closes only
 * with the same character, at least as many of them, and nothing else on the line.
 */
export function fenceTracker(): (line: string) => boolean {
  let open: { char: string; length: number } | null = null;
  return (line) => {
    const match = /^\s*(`{3,}|~{3,})(.*)$/.exec(line);
    const marker = match?.[1] ?? '';
    const rest = match?.[2] ?? '';
    if (open === null) {
      // A backtick fence's info string can't contain a backtick; otherwise it's inline code.
      if (match === null || (marker.startsWith('`') && rest.includes('`'))) return false;
      open = { char: marker.charAt(0), length: marker.length };
      return true;
    }
    if (match !== null && marker.charAt(0) === open.char && marker.length >= open.length && rest.trim() === '') open = null;
    return true;
  };
}

/** Split one table row into cells, keeping pipes that sit inside code spans or are escaped. */
export function splitRow(line: string): string[] {
  let text = line.trim();
  if (text.startsWith('|')) text = text.slice(1);
  if (text.endsWith('|') && !text.endsWith('\\|')) text = text.slice(0, -1);
  const cells: string[] = [];
  let cell = '';
  let ticks = 0; // Length of the backtick run that opened the current code span, or 0.
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (char === '\\' && text[i + 1] === '|') {
      cell += '|';
      i++;
      continue;
    }
    if (char === '`') {
      let run = 1;
      while (text[i + run] === '`') run++;
      if (ticks === 0) ticks = run;
      else if (run === ticks) ticks = 0;
      cell += '`'.repeat(run);
      i += run - 1;
      continue;
    }
    if (char === '|' && ticks === 0) {
      cells.push(cell.trim());
      cell = '';
      continue;
    }
    cell += char;
  }
  cells.push(cell.trim());
  return cells;
}

const SEPARATOR = /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/;

export function parseTables(markdown: string): Table[] {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  const tables: Table[] = [];
  let section = '';
  const fenced = fenceTracker();
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] ?? '';
    if (fenced(line)) continue;
    const heading = /^#{1,6}\s+(.+?)\s*#*\s*$/.exec(line);
    if (heading?.[1] !== undefined) {
      section = heading[1];
      continue;
    }
    const next = lines[i + 1] ?? '';
    if (!line.trim().startsWith('|') || !SEPARATOR.test(next)) continue;
    const header = splitRow(line);
    const rows: string[][] = [];
    let j = i + 2;
    for (; j < lines.length && (lines[j] ?? '').trim().startsWith('|'); j++) {
      rows.push(splitRow(lines[j] ?? ''));
    }
    tables.push({ header, rows, section, line: i + 1 });
    i = j - 1;
  }
  return tables;
}

/** Find the one table whose header matches exactly. Throws when there is none or several. */
export function findTable(tables: Table[], header: readonly string[], where: string): Table {
  const matches = tables.filter(
    (table) => table.header.length === header.length && table.header.every((cell, i) => cell === header[i]),
  );
  if (matches.length !== 1) {
    throw new Error(
      `Expected one table in ${where} with the columns "${header.join(' | ')}", found ${matches.length}. ` +
        'The website reads this table, so keep its header or update website/src/lib/repo.',
    );
  }
  return matches[0] as Table;
}

/** The text of every code span in a cell, in order. */
export function codeSpans(cell: string): string[] {
  return [...cell.matchAll(/(`+)(.+?)\1/g)].map((match) => (match[2] ?? '').trim());
}

/** Fenced code blocks with their language, for example every ```sh block in the README. */
export function codeBlocks(markdown: string): { lang: string; code: string }[] {
  const blocks: { lang: string; code: string }[] = [];
  const pattern = /^(\s*)(```+|~~~+)([\w-]*)[^\n]*\n([\s\S]*?)^\1\2\s*$/gm;
  for (const match of markdown.replace(/\r\n/g, '\n').matchAll(pattern)) {
    const indent = match[1] ?? '';
    const code = (match[4] ?? '')
      .split('\n')
      .map((line) => (line.startsWith(indent) ? line.slice(indent.length) : line))
      .join('\n')
      .replace(/\n$/, '');
    blocks.push({ lang: match[3] ?? '', code });
  }
  return blocks;
}
