#!/usr/bin/env node
/**
 * Serves the built site the way vercel.json tells Vercel to: clean URLs without trailing slashes,
 * the 404 page, the redirects and the response headers, including the production
 * Content-Security-Policy. The end-to-end tests and Lighthouse run against this server, so they
 * check the real configuration rather than a dev server. Run `npm run build` first.
 *
 * Usage: node scripts/serve.mjs [--port 4321] [--host codepail.dev] [--dist dist]
 * --host is the domain the server answers as, for vercel.json rules that match on the host. The
 * server listens on 127.0.0.1 only.
 */
import { createReadStream, existsSync, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const here = path.dirname(fileURLToPath(import.meta.url));
const website = path.resolve(here, '..');
const { values } = parseArgs({
  options: {
    port: { type: 'string', default: process.env.PORT ?? '4321' },
    host: { type: 'string', default: 'codepail.dev' },
    dist: { type: 'string', default: path.join(website, 'dist') },
  },
});
const dist = path.resolve(values.dist);
const notFoundPage = path.join(dist, '404.html');
if (!existsSync(notFoundPage)) {
  console.error(`No built site in ${dist}. Run npm run build first, or npm run build:analytics for dist-analytics.`);
  process.exit(1);
}

const types = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json',
  '.xml': 'application/xml',
  '.txt': 'text/plain; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8',
  '.gz': 'application/gzip',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.webmanifest': 'application/manifest+json',
  '.woff2': 'font/woff2',
};

/**
 * vercel.json source patterns, limited to the forms this site uses: a literal path, optionally
 * ending in (.*) or :name*, and (.*) followed by escaped extensions, such as /(.*)\\.md.
 */
function pattern(source) {
  if (!/^\/[\w/.-]*(\(\.\*\)(\\\.\w+)*|:\w+\*)?$/.test(source)) {
    throw new Error(`scripts/serve.mjs does not understand the vercel.json source "${source}". Extend pattern().`);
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
 * Read vercel.json and refuse anything this emulator would get wrong, so a test run never passes
 * against rules it silently ignored.
 */
function loadConfig() {
  const config = JSON.parse(readFileSync(path.join(website, 'vercel.json'), 'utf8'));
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
  if (unknown.length > 0) throw new Error(`scripts/serve.mjs does not emulate vercel.json's ${unknown.join(', ')}. Extend it.`);
  const rules = (list, kind) =>
    (list ?? []).map((rule) => {
      if (rule.missing !== undefined) throw new Error(`scripts/serve.mjs does not emulate "missing" in vercel.json ${kind}.`);
      for (const condition of rule.has ?? []) {
        if (condition.type !== 'host' || typeof condition.value !== 'string') {
          throw new Error(`scripts/serve.mjs only emulates "has" conditions on an exact host, in vercel.json ${kind}.`);
        }
      }
      return { ...rule, regex: pattern(rule.source) };
    });
  return { ...config, redirects: rules(config.redirects, 'redirects'), headers: rules(config.headers, 'headers') };
}

const config = loadConfig();
const matchesHost = (rule) => (rule.has ?? []).every((condition) => condition.value === values.host);

function resolve(pathname) {
  const inside = (file) => {
    const relative = path.relative(dist, file);
    return relative !== '' && !relative.startsWith('..') && !path.isAbsolute(relative);
  };
  const candidates = pathname === '/' ? ['index.html'] : [`${pathname}.html`, pathname];
  for (const candidate of candidates) {
    const full = path.join(dist, candidate);
    if (inside(full) && existsSync(full) && statSync(full).isFile()) return full;
  }
  return null;
}

const server = createServer((request, response) => {
  const url = new URL(request.url ?? '/', `http://${values.host}`);
  let pathname;
  try {
    pathname = decodeURIComponent(url.pathname);
  } catch {
    response.statusCode = 400;
    return response.end('Bad request');
  }
  const send = (status, headers, file) => {
    // The type comes from the file's extension, unless a vercel.json rule sets one, as on Vercel.
    if (file !== undefined) response.setHeader('Content-Type', types[path.extname(file)] ?? 'application/octet-stream');
    for (const rule of config.headers) {
      if (matchesHost(rule) && rule.regex.test(pathname)) {
        for (const { key, value } of rule.headers) response.setHeader(key, value);
      }
    }
    for (const [key, value] of Object.entries(headers)) response.setHeader(key, value);
    response.statusCode = status;
    if (file === undefined || request.method === 'HEAD') return response.end();
    createReadStream(file)
      .on('error', (error) => {
        console.error(`Could not read ${file}: ${error.message}`);
        response.destroy(error);
      })
      .pipe(response);
  };

  // Redirects keep the query string, as Vercel's do.
  for (const rule of config.redirects) {
    const match = matchesHost(rule) && rule.regex.exec(pathname);
    if (match) {
      const destination = rule.destination.replace(/:\w+\*/, match[1] ?? '');
      return send(rule.permanent ? 308 : 307, { Location: `${destination}${url.search}` });
    }
  }
  // cleanUrls: /about.html and /index.html redirect to /about and /.
  if (config.cleanUrls && /\.html$/.test(pathname)) {
    const clean = pathname.replace(/(\/index)?\.html$/, '') || '/';
    return send(308, { Location: `${clean}${url.search}` });
  }
  // trailingSlash: false: /about/ redirects to /about.
  if (config.trailingSlash === false && pathname.length > 1 && pathname.endsWith('/')) {
    return send(308, { Location: `${pathname.replace(/\/+$/, '')}${url.search}` });
  }
  const file = resolve(pathname);
  if (file !== null) return send(200, {}, file);
  return send(404, {}, notFoundPage);
});

server.listen(Number(values.port), '127.0.0.1', () => {
  console.log(`Serving ${path.relative(process.cwd(), dist) || '.'} as ${values.host} at http://127.0.0.1:${values.port}`);
});
