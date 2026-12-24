import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { expect, test } from '@playwright/test';

/** The check of the live site (scripts/check-live.mjs), run on the build that these tests serve. */
async function check(url: string, ...more: string[]) {
  const child = spawn(process.execPath, ['scripts/check-live.mjs', '--url', url, ...more], { env: { ...process.env, GITHUB_ACTIONS: '', GITHUB_STEP_SUMMARY: '' } });
  let stdout = '';
  let stderr = '';
  child.stdout.on('data', (data: Buffer) => (stdout += data.toString()));
  child.stderr.on('data', (data: Buffer) => (stderr += data.toString()));
  const status = await new Promise<number | null>((resolve) => child.on('close', resolve));
  return { status, stdout, stderr };
}

interface Answer {
  status: number;
  headers: Headers;
  body: Buffer;
}

/** Runs the check on the served site with some answers changed, by path. */
async function checkChanged(site: string, changes: Record<string, (answer: Answer) => void>, ...more: string[]) {
  const server = createServer((request, response) => {
    void (async () => {
      const got = await fetch(new URL(request.url ?? '/', site), { redirect: 'manual' });
      const answer = { status: got.status, headers: new Headers(got.headers), body: Buffer.from(await got.arrayBuffer()) };
      changes[request.url ?? '/']?.(answer);
      for (const name of ['content-length', 'content-encoding', 'transfer-encoding', 'connection']) answer.headers.delete(name);
      response.writeHead(answer.status, Object.fromEntries(answer.headers)).end(answer.body);
    })();
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    return await check(`http://127.0.0.1:${(server.address() as AddressInfo).port}`, ...more);
  } finally {
    server.close();
  }
}

const missing = (answer: Answer) => {
  answer.status = 404;
};
const edit = (from: string | RegExp, to: string) => (answer: Answer) => {
  const text = answer.body.toString('utf8');
  const changed = text.replace(from, to);
  if (changed === text) throw new Error(`Nothing to change: ${from}`);
  answer.body = Buffer.from(changed);
};

test('the live check passes on the site as vercel.json describes it, and looks at all of it', async ({ baseURL, request }) => {
  const result = await check(baseURL ?? '');
  expect(result.stderr).toBe('');
  expect(result.stdout).toMatch(/^Live site OK: \d+ addresses on http:\/\/127\.0\.0\.1:\d+, built from [0-9a-f]{40}\.\n$/);
  expect(result.status).toBe(0);
  const pages = (await (await request.get('/sitemap-0.xml')).text()).split('<loc>').length - 1;
  const { skills } = (await (await request.get('/.well-known/agent-skills/index.json')).json()) as { skills: unknown[] };
  // Each page and its Markdown copy, each archive, and at least the sitemaps, the skills index, the
  // three text files, the 404 page, two redirects, a style and a script.
  expect(Number(/\d+/.exec(result.stdout)?.[0])).toBeGreaterThanOrEqual(2 * pages + skills.length + 11);
});

test('the live check names everything that is wrong with a site', async ({ baseURL, request }) => {
  const site = baseURL ?? '';
  const home = await (await request.get('/')).text();
  const style = /href="(\/_astro\/[^"]+\.css)"/.exec(home)?.[1] ?? '';
  const script = /src="(\/_astro\/[^"]+\.js)"/.exec(home)?.[1] ?? '';
  const { skills } = (await (await request.get('/.well-known/agent-skills/index.json')).json()) as { skills: { url: string }[] };
  const archive = new URL(skills.at(-1)?.url ?? '', `${site}/.well-known/agent-skills/`).pathname;
  const result = await checkChanged(site, {
    '/': edit(/\/commit\/[0-9a-f]{40}"/g, '/commit/unknown"'),
    '/trust': missing,
    '/about': edit(/<link rel="canonical" href="[^"]+"/, '<link rel="canonical" href="https://example.com/"'),
    '/start': edit('</html>', ''),
    '/skills': edit('</head>', '<meta name="robots" content="noindex"></head>'),
    '/skills/ci': (answer) => answer.headers.set('X-Frame-Options', 'ALLOWALL'),
    '/skills/deps': (answer) => answer.headers.set('X-Robots-Tag', 'noindex'),
    '/start.md': edit('---\n', ''),
    '/sitemap-index.xml': edit('sitemap-0.xml', 'sitemap-9.xml'),
    '/sitemap-0.xml': edit(/<url><loc>[^<]*\/skills\/wrap<\/loc>.*?<\/url>/, ''),
    '/skills.html': (answer) => answer.headers.set('Location', '/start'),
    '/no-such-page': (answer) => {
      answer.status = 200;
    },
    '/social/og-image.png': missing,
    [archive]: (answer) => {
      answer.body = Buffer.concat([answer.body, Buffer.from('x')]);
    },
    [style]: missing,
    [script]: edit(/^/, 'import("./gone.js");'),
  });
  expect(result.status).toBe(1);
  const problems = result.stderr.split('\n').filter((line) => line.startsWith('- '));
  const expected = [
    '- /: does not name the commit',
    '- /trust: HTTP 404, not 200',
    '- /about: its canonical address is https://example.com/',
    '- /start: is cut off',
    '- /skills: kept out of search by its robots tag',
    '- /skills/ci: X-Frame-Options is "ALLOWALL"',
    '- /skills/deps: kept out of search by X-Robots-Tag',
    '- /start.md: does not start with its front matter',
    '- /sitemap-index.xml: does not list /sitemap-0.xml',
    '- /sitemap-0.xml: does not list /skills/wrap',
    '/skills.html: HTTP 308 to ',
    '- /no-such-page: HTTP 200, not 404',
    '- /social/og-image.png: HTTP 404',
    `- ${archive}: its digest is `,
    `- ${style}: HTTP 404`,
    '- /_astro/gone.js: HTTP 404',
  ];
  for (const problem of expected) expect(result.stderr).toContain(problem);
  expect(problems).toHaveLength(expected.length);
});

test('the live check can insist on the commit that was deployed', async ({ baseURL }) => {
  const built = /built from ([0-9a-f]{40})/.exec((await check(baseURL ?? '')).stdout)?.[1] ?? '';
  expect((await check(baseURL ?? '', '--commit', built)).status).toBe(0);
  const other = '0'.repeat(40);
  const result = await check(baseURL ?? '', '--commit', other);
  expect(result.status).toBe(1);
  expect(result.stderr).toContain(`- /: was built from ${built}, not ${other}`);
});

test('the live check fails on a site served without the policy, and names the header', async ({ baseURL }) => {
  // The server that answers as a preview deployment, which playwright.config.ts starts for WebKit.
  const preview = new URL(baseURL ?? '');
  preview.port = String(Number(preview.port) + 2);
  const result = await check(preview.origin);
  expect(result.status).toBe(1);
  expect(result.stderr).toContain('- /: Content-Security-Policy is missing, not "default-src');
  expect(result.stderr).not.toContain('X-Frame-Options');
});

test('the live check fails when nothing answers', async () => {
  test.setTimeout(90_000);
  const result = await check('http://127.0.0.1:9');
  expect(result.status).toBe(1);
  expect(result.stderr).toContain('- /sitemap-0.xml: ');
});
