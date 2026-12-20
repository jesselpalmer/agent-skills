import { readFileSync } from 'node:fs';
import path from 'node:path';

/** Every page in the built sitemap, as paths such as /skills/ci. */
export function sitemapPages(): string[] {
  const xml = readFileSync(path.resolve('dist/sitemap-0.xml'), 'utf8');
  return [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => new URL(match[1] ?? '').pathname);
}
