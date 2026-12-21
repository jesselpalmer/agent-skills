import { quoteLines } from './repo/catalog.ts';
import { exists, readText } from './repo/files.ts';
import { isRepositoryInput } from './repo/inputs.ts';
import { linesUrl, sourceUrl } from '../site.ts';

export interface QuoteLink {
  href: string;
  /** "line 12" or "lines 12 to 14", or undefined when the file no longer holds the quote. */
  where: string | undefined;
}

/**
 * Where a quote's link goes: the lines of its file that hold it, found by the quote's text. If the
 * file no longer holds the quote, the link goes to the whole file. Only a dev server or a
 * CODEPAIL_ALLOW_STALE=1 build gets that far, because checkCatalog stops every other build first;
 * the fallback keeps those rendering, with a warning, while someone fixes the quote.
 */
export function quoteLink(root: string, evidence: { readonly quote: string; readonly source: string }): QuoteLink {
  const readable = isRepositoryInput(evidence.source) && exists(root, evidence.source);
  const lines = readable ? quoteLines(readText(root, evidence.source), evidence.quote) : undefined;
  if (lines === undefined) return { href: sourceUrl(evidence.source), where: undefined };
  const where = lines.endLine === lines.line ? `line ${lines.line}` : `lines ${lines.line} to ${lines.endLine}`;
  return { href: linesUrl(evidence.source, lines.line, lines.endLine), where };
}
