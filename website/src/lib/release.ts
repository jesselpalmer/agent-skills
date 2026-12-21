import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';

/**
 * Built pages that still show a placeholder only the maintainer can fill, such as the link to the
 * maintainer's personal site. Each is marked with class="todo", which site.css draws in a dashed box, so a
 * preview shows what is missing; a production build stops on them (see astro.config.ts).
 */
export function pagesWithPlaceholders(dist: string): string[] {
  return readdirSync(dist, { recursive: true, encoding: 'utf8' })
    .filter((file) => file.endsWith('.html') && /\bclass="(?:[^"]*\s)?todo(?:\s[^"]*)?"/.test(readFileSync(path.join(dist, file), 'utf8')))
    .map((file) => file.split(path.sep).join('/'))
    .sort();
}
