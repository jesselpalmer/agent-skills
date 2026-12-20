#!/usr/bin/env node
/**
 * Serves the built site the way vercel.json tells Vercel to: clean URLs without trailing slashes,
 * the 404 page, the redirects and the response headers, including the production
 * Content-Security-Policy. The end-to-end tests and Lighthouse run against this server, so they
 * check the real configuration rather than a dev server.
 *
 * Usage: node scripts/serve.mjs [--port 4321] [--host codepail.dev] [--dist dist]
 * --host is the domain the server answers as, for vercel.json rules that match on the host.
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
const config = JSON.parse(readFileSync(path.join(website, 'vercel.json'), 'utf8'));

const types = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json',
  '.xml': 'application/xml',
  '.txt': 'text/plain; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.webmanifest': 'application/manifest+json',
  '.woff2': 'font/woff2',
};

/** vercel.json source patterns, limited to the forms this site uses. */
function pattern(source) {
  if (!/^\/[\w/.-]*(\(\.\*\)|:\w+\*)?$/.test(source)) {
    throw new Error(`scripts/serve.mjs does not understand the vercel.json source "${source}". Extend pattern().`);
  }
  const escaped = source
    .replace(/\(\.\*\)$|:\w+\*$/, '\u0000')
    .replace(/[.+?^${}()|[\]\\]/g, '\\$&')
    .replace('\u0000', '(.*)');
  return new RegExp(`^${escaped}$`);
}

const matchesHost = (rule) => (rule.has ?? []).every((condition) => condition.type === 'host' && condition.value === values.host);

function resolve(pathname) {
  const file = path.join(dist, pathname);
  if (!file.startsWith(dist)) return null;
  const candidates = pathname === '/' ? ['index.html'] : [`${pathname}.html`, pathname];
  for (const candidate of candidates) {
    const full = path.join(dist, candidate);
    if (existsSync(full) && statSync(full).isFile()) return full;
  }
  return null;
}

const server = createServer((request, response) => {
  const url = new URL(request.url ?? '/', `http://${values.host}`);
  const pathname = decodeURIComponent(url.pathname);
  const send = (status, headers, file) => {
    for (const rule of config.headers ?? []) {
      if (matchesHost(rule) && pattern(rule.source).test(pathname)) {
        for (const { key, value } of rule.headers) response.setHeader(key, value);
      }
    }
    for (const [key, value] of Object.entries(headers)) response.setHeader(key, value);
    response.statusCode = status;
    if (file === undefined) return response.end();
    response.setHeader('Content-Type', types[path.extname(file)] ?? 'application/octet-stream');
    if (request.method === 'HEAD') return response.end();
    createReadStream(file).pipe(response);
  };

  for (const rule of config.redirects ?? []) {
    const match = matchesHost(rule) && pattern(rule.source).exec(pathname);
    if (match) {
      const destination = rule.destination.replace(/:\w+\*/, match[1] ?? '');
      return send(rule.permanent ? 308 : 307, { Location: destination });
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
  return send(404, {}, path.join(dist, '404.html'));
});

server.listen(Number(values.port), () => {
  console.log(`Serving ${path.relative(process.cwd(), dist) || '.'} as ${values.host} at http://localhost:${values.port}`);
});
