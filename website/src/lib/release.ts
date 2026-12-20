import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';

/**
 * Built pages that still show a placeholder only the maintainer can fill, such as the link to his
 * personal site. Each is marked with class="placeholder", which global.css makes stand out, so a
 * preview shows what is missing; a production build stops on them (see astro.config.ts).
 */
export function pagesWithPlaceholders(dist: string): string[] {
  return readdirSync(dist, { recursive: true, encoding: 'utf8' })
    .filter((file) => file.endsWith('.html') && /\bclass="[^"]*\bplaceholder\b/.test(readFileSync(path.join(dist, file), 'utf8')))
    .map((file) => file.split(path.sep).join('/'))
    .sort();
}
