import { codeSpans, parseTables } from './tables.ts';

/**
 * The behavior checks in tests/*.md: each row gives a prompt with facts and the behavior a fresh
 * agent should show. They are how the project tests skill decisions, so skill pages show them as
 * evidence of what each skill is expected to do.
 */
export interface Scenario {
  prompt: string;
  expected: string;
  /** Repository path of the file the row comes from, such as tests/ci.md. */
  file: string;
  /** Heading of the section the table sits in. */
  section: string;
}

/** Scenario tables have two columns: the prompt with its facts, then the expected behavior. The
 * first column's name varies by file ("Prompt and facts", "Request and setup", ...). */
const EXPECTED = 'Expected behavior';

export function parseScenarios(markdown: string, file: string): Scenario[] {
  return parseTables(markdown)
    .filter((table) => table.header.length === 2 && table.header[1] === EXPECTED)
    .flatMap((table) =>
      table.rows.map(([prompt = '', expected = '']) => ({ prompt, expected, file, section: table.section })),
    );
}

/**
 * The skill a row in tests/workflows.md exercises, judged by its first code span: a direct
 * invocation such as `deliver Fix issue 8, local only` starts with the skill's name. Rows that do
 * not open with an invocation stay unattributed.
 */
export function invokedSkill(prompt: string, skillNames: readonly string[]): string | null {
  const trimmed = prompt.trim();
  const leading = /^(?:Bare\s+|Resume\s+(?:a\s+)?)?`([^`]+)`/.exec(trimmed);
  const span = leading?.[1] ?? (trimmed.startsWith('`') ? codeSpans(trimmed)[0] : undefined);
  if (span === undefined) return null;
  const word = span.split(/\s+/)[0] ?? '';
  return skillNames.includes(word) ? word : null;
}
