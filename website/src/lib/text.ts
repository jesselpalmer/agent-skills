/** Small helpers for writing numbers and lists in running text. */

/** The numbers written as words in prose, zero to twelve, each at its own index. */
export const NUMBER_WORDS: readonly string[] = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'];

/** "five" for 5, as a style guide would write small numbers in prose; digits from 13 up. */
export function numberWord(n: number): string {
  return NUMBER_WORDS[n] ?? String(n);
}

export function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The text with its first letter lowercased, for a label inside a sentence: "Open PR" becomes "open PR". */
export function lowerFirst(text: string): string {
  return text.charAt(0).toLowerCase() + text.slice(1);
}

/** "a, b and c". */
export function listJoin(items: readonly string[], conjunction: 'and' | 'or' = 'and'): string {
  if (items.length <= 1) return items.join('');
  return `${items.slice(0, -1).join(', ')} ${conjunction} ${items.at(-1)}`;
}

/** "about 21,800" for 21,782: rounded to the nearest hundred, for counts that change with every edit. */
export function about(n: number): string {
  return `about ${(Math.round(n / 100) * 100).toLocaleString('en-US')}`;
}

/** "1 line", "53 lines". */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString('en-US')} ${n === 1 ? one : many}`;
}

/** Text made safe to put in HTML, for strings a component builds and renders with set:html. */
export function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/**
 * HTML for a command, path or URL that may wrap after a slash when a line is too narrow for it.
 * Only a slash between two names breaks, and only before six or more characters, so short paths
 * stay whole. Copying is unaffected: <wbr> adds no character.
 */
export function softBreaks(text: string): string {
  return escapeHtml(text).replace(/(?<=[A-Za-z0-9_.~-])\/(?=[A-Za-z0-9_.~-]{6,})/g, '/<wbr>');
}
