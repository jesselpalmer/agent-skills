import { parse } from 'yaml';

export interface Frontmatter {
  data: Record<string, unknown>;
  body: string;
}

/** Split a Markdown file into its YAML frontmatter and body. */
export function splitFrontmatter(text: string, where: string): Frontmatter {
  const normalized = text.replace(/\r\n/g, '\n');
  if (!normalized.startsWith('---\n')) {
    throw new Error(`${where} must open with YAML frontmatter.`);
  }
  const end = normalized.indexOf('\n---\n', 4);
  if (end === -1) throw new Error(`${where} has unterminated frontmatter.`);
  const data: unknown = parse(normalized.slice(4, end));
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error(`${where} frontmatter must be a map.`);
  }
  return { data: data as Record<string, unknown>, body: normalized.slice(end + 5) };
}

export function requireString(data: Record<string, unknown>, key: string, where: string): string {
  const value = data[key];
  if (typeof value !== 'string' || value.trim() === '') {
    throw new Error(`${where} needs a non-empty "${key}".`);
  }
  return value;
}
