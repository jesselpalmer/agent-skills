import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';

/**
 * Whether this build must stop on a placeholder: Vercel's production builds, and builds in GitHub
 * Actions, because a merge to main deploys to production and CI should say so before the merge.
 * Vercel previews and other local builds keep placeholders, marked, so they can be reviewed.
 */
export function refusesPlaceholders(env: NodeJS.ProcessEnv): boolean {
  return env['VERCEL_ENV'] === 'production' || env['GITHUB_ACTIONS'] === 'true';
}

/**
 * Built pages that still show a placeholder only the maintainer can fill. Each is marked with
 * class="todo", which site.css draws in a dashed box, so a preview shows what is missing; builds
 * that refusesPlaceholders names stop on them (see astro.config.ts).
 */
export function pagesWithPlaceholders(dist: string): string[] {
  return readdirSync(dist, { recursive: true, encoding: 'utf8' })
    .filter((file) => file.endsWith('.html') && /\bclass="(?:[^"]*\s)?todo(?:\s[^"]*)?"/.test(readFileSync(path.join(dist, file), 'utf8')))
    .map((file) => file.split(path.sep).join('/'))
    .sort();
}
