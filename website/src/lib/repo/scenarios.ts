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

/**
 * Scenario tables have two columns: the prompt with its facts, then "Expected behavior". The first
 * column's name varies by file ("Prompt and facts", "Request and setup", ...).
 */
const EXPECTED = 'Expected behavior';

export interface ParsedScenarios {
  scenarios: Scenario[];
  /** Tables or rows that look like test cases but can't be read, so the site would drop them. */
  problems: string[];
}

export function parseScenarios(markdown: string, file: string): ParsedScenarios {
  const scenarios: Scenario[] = [];
  const problems: string[] = [];
  for (const table of parseTables(markdown)) {
    const isScenarioTable = table.header.length === 2 && table.header[1] === EXPECTED;
    if (!isScenarioTable) {
      if (table.header.some((cell) => /^expected\b/i.test(cell))) {
        problems.push(`${file}:${table.line}: a test case table needs two columns, the second named "${EXPECTED}".`);
      }
      continue;
    }
    table.rows.forEach((row, i) => {
      if (row.length !== 2) {
        problems.push(`${file}:${table.line + 2 + i}: this row has ${row.length} cells, not 2. Write a | inside a cell as \\|.`);
        return;
      }
      const [prompt = '', expected = ''] = row;
      scenarios.push({ prompt, expected, file, section: table.section });
    });
  }
  return { scenarios, problems };
}

/**
 * The skill a row in tests/workflows.md exercises, judged by its first code span: a direct
 * invocation such as `deliver Fix issue 8, local only` starts with the skill's name, optionally
 * after "Bare" or "Resume" ("Resume a `deliver` run"). Rows that do not open with an invocation
 * stay unattributed.
 */
export function invokedSkill(prompt: string, skillNames: readonly string[]): string | null {
  const trimmed = prompt.trim();
  const leading = /^(?:Bare\s+|Resume\s+(?:a\s+)?)?`([^`]+)`/.exec(trimmed);
  const span = leading?.[1] ?? (trimmed.startsWith('`') ? codeSpans(trimmed)[0] : undefined);
  if (span === undefined) return null;
  const word = span.split(/\s+/)[0] ?? '';
  return skillNames.includes(word) ? word : null;
}
