import { numberWord } from './text.ts';

/**
 * What two recorded runs found in this project's own installer, read from their reports at build
 * time (src/data/demos/<folder>/report.md): the panel review's numbered findings and the coverage
 * audit's ranked gaps, each with the first place in the code it names, and each report's own list
 * of what it did not verify. Nothing here is typed by hand, so the Trust page can't drift from the
 * reports, and a report that changes shape stops the build instead of losing a finding.
 */

/** A file and lines, as a report writes them: `install.py:395-396`. */
export interface CodeRef {
  readonly path: string;
  readonly from: number;
  readonly to: number;
}

export interface Finding {
  readonly number: number;
  /** The report's own words, as inline Markdown. */
  readonly title: string;
  readonly ref: CodeRef;
  /** A sentence of the finding kept beside its title, word for word. */
  readonly note?: string;
}

export interface PanelFindings {
  readonly findings: readonly Finding[];
  /** The report's sentence on how the findings were checked. */
  readonly checked: string;
  readonly unverified: readonly string[];
}

export interface CoverageGaps {
  readonly gaps: readonly Finding[];
  /** The report's sentences on how each gap was confirmed. */
  readonly confirmed: string;
  readonly unverified: readonly string[];
}

const REF = /`((?:[\w.-]+\/)*[\w.-]+\.py):(\d+)(?:-(\d+))?`/;

/** The body under a `## heading` of a Markdown report, up to the next `## `. */
export function reportSection(report: string, heading: string): string {
  const lines = report.replace(/\r\n/g, '\n').split('\n');
  const start = lines.indexOf(`## ${heading}`);
  if (start === -1) throw new Error(`The report has no section "## ${heading}", which the Trust page lists.`);
  const end = lines.findIndex((line, i) => i > start && line.startsWith('## '));
  return lines.slice(start + 1, end === -1 ? undefined : end).join('\n');
}

/** The first `file.py:line` or `file.py:from-to` in a piece of a report. */
export function firstRef(text: string): CodeRef {
  const match = REF.exec(text);
  if (match?.[1] === undefined || match[2] === undefined) throw new Error(`No code reference like \`install.py:12\` in: ${text.slice(0, 80)}`);
  const from = Number(match[2]);
  const to = match[3] === undefined ? from : Number(match[3]);
  if (to < from) throw new Error(`The code reference ${match[0]} ends before it starts.`);
  return { path: match[1], from, to };
}

/** The first sentence of a piece of a report. A period inside a code span doesn't end it. */
export function firstSentence(text: string): string {
  const match = /^((?:`[^`]*`|[^`])+?[.!?])(?:\s|$)/.exec(text.trim());
  if (match?.[1] === undefined) throw new Error(`No sentence in: ${text.slice(0, 80)}`);
  return match[1];
}

/** The bold leads of a bulleted list, without their final period: `- **Python 3.9 and 3.15**, ...` gives "Python 3.9 and 3.15". */
export function boldLeads(section: string): string[] {
  return [...section.matchAll(/^- \*\*(.+?)\*\*/gm)].map((m) => (m[1] ?? '').replace(/\.$/, ''));
}

/**
 * The lines of a section in the shape the site reads, as matches of `reader`. Stops the build when
 * a line looks like one (`candidate`, looser than the reader on purpose) but is in another shape,
 * naming the lines, so an item can't go missing.
 */
function readLines(section: string, reader: RegExp, candidate: RegExp, what: string): RegExpExecArray[] {
  const read: RegExpExecArray[] = [];
  const other: string[] = [];
  for (const line of section.split('\n')) {
    const match = reader.exec(line);
    if (match !== null) read.push(match);
    else if (candidate.test(line)) other.push(line);
  }
  if (other.length > 0) {
    const count = other.length === 1 ? '1 line that looks' : `${other.length} lines that look`;
    throw new Error(`The report has ${count} like ${what}, but not in the shape the site reads: ${other.join(' / ').slice(0, 200)}`);
  }
  return read;
}

/** A numbered list item as CommonMark allows it: up to three spaces in, then 1. or 1) */
const ITEM = /^ {0,3}\d{1,9}[.)]\s/;
/** A table row that starts with a number. */
const ROW = /^\s*\|\s*\d+\s*\|/;
/** The shapes the site reads: a panel finding, a gap the coverage answer names, and a row of smaller gaps. */
const FINDING = /^(\d+)\. \*\*(.+?)\*\*\s+(.*)$/;
const NAMED_GAP = /^(\d+)\. \*\*(.+?)\*\*\s*$/;
const GAP_ROW = /^\| (\d+) \| (.+?) \| (.+?) \|/;

function numbered(found: readonly { number: number }[], what: string): void {
  found.forEach((item, i) => {
    if (item.number !== i + 1) throw new Error(`The ${what} should be numbered 1 to ${found.length} in order; item ${i + 1} is numbered ${item.number}.`);
  });
  if (found.length === 0) throw new Error(`The report lists no ${what}.`);
}

/**
 * The panel report's findings: each numbered item's bold title, the first code reference after
 * it, and the sentence of it that `notes` keeps beside the title, which must be in that finding.
 */
export function panelFindings(report: string, notes: Readonly<Record<number, string>> = {}): PanelFindings {
  const section = reportSection(report, 'Findings');
  const findings = readLines(section, FINDING, ITEM, 'panel findings').map((m): Finding => {
    const number = Number(m[1]);
    const rest = m[3] ?? '';
    const note = notes[number];
    if (note !== undefined && !rest.includes(note)) throw new Error(`Finding ${number} of the panel report no longer says: ${note}`);
    return { number, title: m[2] ?? '', ref: firstRef(rest), ...(note !== undefined ? { note } : {}) };
  });
  numbered(findings, 'panel findings');
  const unknown = Object.keys(notes).filter((key) => !findings.some((finding) => String(finding.number) === key));
  if (unknown.length > 0) throw new Error(`A note is kept for panel finding ${unknown.join(', ')}, which the report does not have.`);
  const checked = /^All are low severity\..*$/m.exec(section)?.[0];
  if (checked === undefined) throw new Error('The panel report no longer says how its findings were checked ("All are low severity. ...").');
  const unverified = boldLeads(reportSection(report, 'What was not verified'));
  if (unverified.length === 0) throw new Error('The panel report lists nothing as not verified.');
  return { findings, checked, unverified };
}

/**
 * The coverage report's gaps, in its own order: the ones its answer names, each with the Code line
 * of its section under "Confirmed gaps, ranked", then the rows of the table of smaller gaps.
 */
export function coverageGaps(report: string): CoverageGaps {
  const answer = reportSection(report, 'Answer');
  const ranked = reportSection(report, 'Confirmed gaps, ranked');
  const top = readLines(answer, NAMED_GAP, ITEM, 'gaps the answer names').map((m): Finding => {
    const number = Number(m[1]);
    const body = new RegExp(String.raw`^### ${number}\. .*\n([\s\S]*?)(?=^### |(?![\s\S]))`, 'm').exec(ranked)?.[1];
    const code = body === undefined ? undefined : /^- \*\*Code:\*\*(.*)$/m.exec(body)?.[1];
    if (code === undefined) throw new Error(`The coverage report has no Code line for gap ${number}.`);
    return { number, title: m[2] ?? '', ref: firstRef(code) };
  });
  const rows = readLines(ranked, GAP_ROW, ROW, 'rows of smaller gaps').map((m): Finding => ({
    number: Number(m[1]),
    title: firstSentence(m[2] ?? ''),
    ref: firstRef(m[3] ?? ''),
  }));
  const gaps = [...top, ...rows];
  numbered(gaps, 'coverage gaps');
  const said = /Each of the (\w+) was confirmed three ways\. (.+)$/m.exec(answer);
  const confirmed = said?.[2];
  if (said === null || confirmed === undefined) throw new Error('The coverage report no longer says how each gap was confirmed ("Each of the nine was confirmed three ways. ...").');
  if (said[1] !== numberWord(gaps.length) && said[1] !== String(gaps.length)) throw new Error(`The coverage report says each of the ${said[1]} gaps was confirmed, but the site read ${gaps.length}.`);
  const unverified = boldLeads(reportSection(report, 'Not verified'));
  if (unverified.length === 0) throw new Error('The coverage report lists nothing as not verified.');
  return { gaps, confirmed, unverified };
}

/** "install.py:395-396" for a reference, as the reports write it. */
export function refText(ref: CodeRef): string {
  return ref.from === ref.to ? `${ref.path}:${ref.from}` : `${ref.path}:${ref.from}-${ref.to}`;
}
