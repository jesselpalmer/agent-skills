/**
 * Reads vercel.json's redirects and headers, for serve.mjs, which serves a build by them, and
 * check-live.mjs, which checks that the live site follows them.
 */
import { readFileSync } from 'node:fs';

/**
 * vercel.json source patterns, limited to the forms this site uses: a literal path, optionally
 * ending in (.*) or :name*, and (.*) followed by escaped extensions, such as /(.*)\\.md.
 */
function pattern(source) {
  if (!/^\/[\w/.-]*(\(\.\*\)(\\\.\w+)*|:\w+\*)?$/.test(source)) {
    throw new Error(`scripts/vercel-config.mjs does not understand the vercel.json source "${source}". Extend pattern().`);
  }
  const escaped = source
    .replace(/\(\.\*\)|:\w+\*$/, '\u0000')
    .replace(/\\\./g, '\u0001')
    .replace(/[.+?^${}()|[\]\\]/g, '\\$&')
    .replace('\u0000', '(.*)')
    .replace(/\u0001/g, '\\.');
  return new RegExp(`^${escaped}$`);
}

/**
 * Read vercel.json and refuse anything read wrongly here, so a test run never passes
 * against rules it silently ignored.
 */
export function loadVercelConfig() {
  const config = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf8'));
  const known = new Set([
    '$schema',
    'framework',
    'installCommand',
    'buildCommand',
    'outputDirectory',
    'ignoreCommand',
    'cleanUrls',
    'trailingSlash',
    'redirects',
    'headers',
  ]);
  const unknown = Object.keys(config).filter((key) => !known.has(key));
  if (unknown.length > 0) throw new Error(`scripts/vercel-config.mjs does not emulate vercel.json's ${unknown.join(', ')}. Extend it.`);
  const rules = (list, kind) =>
    (list ?? []).map((rule) => {
      if (rule.missing !== undefined) throw new Error(`scripts/vercel-config.mjs does not emulate "missing" in vercel.json ${kind}.`);
      for (const condition of rule.has ?? []) {
        if (condition.type !== 'host' || typeof condition.value !== 'string') {
          throw new Error(`scripts/vercel-config.mjs only emulates "has" conditions on an exact host, in vercel.json ${kind}.`);
        }
      }
      return { ...rule, regex: pattern(rule.source) };
    });
  return { ...config, redirects: rules(config.redirects, 'redirects'), headers: rules(config.headers, 'headers') };
}

/** Whether a rule applies on this host. */
export const forHost = (rule, host) => (rule.has ?? []).every((condition) => condition.value === host);
