import { describe, expect, test } from 'vitest';
import { renderInline, renderMarkdown, resolveRepoLink } from '../../src/lib/markdown.ts';
import { commit } from '../../src/site.ts';

/** Links to repository files are pinned to the commit the site was built from. */
const at = (kind: 'blob' | 'tree', file: string) => `https://github.com/jesselpalmer/codepail/${kind}/${commit()}/${file}`;

const names = new Set(['deliver', 'panel', 'prune', 'reconcile']);

describe('links in repository files', () => {
  test('a link to another skill goes to its page on this site', () => {
    expect(resolveRepoLink('../panel/SKILL.md', 'skills/deliver/SKILL.md', names)).toBe('/skills/panel');
    expect(resolveRepoLink('../reconcile/SKILL.md#apply', 'skills/backlog/SKILL.md', names)).toBe(
      '/skills/reconcile#md-apply',
    );
  });

  test('a link to any other repository file goes to GitHub', () => {
    expect(resolveRepoLink('scripts/delete_local.py', 'skills/prune/SKILL.md', names)).toBe(
      at('blob', 'skills/prune/scripts/delete_local.py'),
    );
    expect(resolveRepoLink('tests/', 'README.md', names)).toBe(at('tree', 'tests/'));
  });

  test("a skill's own anchors go to its page, other files' anchors go to GitHub", () => {
    // The skill page prefixes the file's heading ids, so they can't clash with its own sections.
    expect(resolveRepoLink('#merge', 'skills/deliver/SKILL.md', names)).toBe('/skills/deliver#md-merge');
    expect(resolveRepoLink('#compatibility', 'README.md', names)).toBe(at('blob', 'README.md#compatibility'));
  });

  test('README anchors with a home on this site go there', () => {
    expect(resolveRepoLink('#compatibility', 'README.md', names, { compatibility: '/start#compatibility' })).toBe(
      '/start#compatibility',
    );
  });

  test('external links are left alone', () => {
    expect(resolveRepoLink('https://agentskills.io/specification', 'README.md', names)).toBe(
      'https://agentskills.io/specification',
    );
    expect(resolveRepoLink('mailto:someone@example.com', 'README.md', names)).toBe('mailto:someone@example.com');
    expect(resolveRepoLink('//example.com/x', 'README.md', names)).toBe('https://example.com/x');
  });

  test('a link that starts with / resolves from the repository root, as on GitHub', () => {
    expect(resolveRepoLink('/README.md#install', 'skills/prune/SKILL.md', names)).toBe(at('blob', 'README.md#install'));
    expect(resolveRepoLink('/skills/panel/SKILL.md', 'README.md', names)).toBe('/skills/panel');
  });

  test('a link with any other scheme stops the build', () => {
    expect(() => resolveRepoLink('javascript:alert(1)', 'README.md', names)).toThrow(/javascript: link/);
    expect(() => resolveRepoLink('data:text/html,x', 'README.md', names)).toThrow(/data: link/);
  });

  test('a link out of the repository stops the build', () => {
    expect(() => resolveRepoLink('../../../etc/passwd', 'skills/deliver/SKILL.md', names)).toThrow(/outside/);
  });
});

describe('rendering', () => {
  test("headings move down so a file's # heading fits under the page's own", async () => {
    const { html } = await renderMarkdown('# Top\n\n## Next', 'skills/deliver/SKILL.md', names, { headingOffset: 2 });
    expect(html).toMatch(/<h3[^>]*>Top<\/h3>/);
    expect(html).toMatch(/<h4[^>]*>Next<\/h4>/);
  });

  test('headings move up when a deep section is shown on its own', async () => {
    const { html } = await renderMarkdown('#### Without a plugin\n\n# Top', 'README.md', names, { headingOffset: -1 });
    expect(html).toMatch(/<h3[^>]*>Without a plugin<\/h3>/);
    expect(html).toMatch(/<h1[^>]*>Top<\/h1>/);
  });

  test('shell blocks get a copy button only when asked', async () => {
    const markdown = '```sh\npython3 install.py\n```';
    const plain = await renderMarkdown(markdown, 'README.md', names);
    expect(plain.html).not.toContain('data-copy');
    const copyable = await renderMarkdown(markdown, 'README.md', names, { copyShell: true });
    expect(copyable.html).toContain('data-copy="python3 install.py"');
    // The same markup as CommandBlock.astro: in place from the first paint, and CSS hides it until the script wires it.
    expect(copyable.html).toMatch(/<div class="block cmd one"><pre[^>]*>.*<\/pre><button class="copy" type="button"[^>]*aria-label="Copy the python3 install.py command"[^>]*>Copy<\/button><\/div>/s);
    expect(copyable.html).not.toMatch(/<button[^>]*hidden/);
  });

  test('each line of a shell block is its own line after a "$" that is not copied, its words unbreakable', async () => {
    const markdown = '```sh\ncd codepail\npython3 install.py --dry-run\n```';
    const { html } = await renderMarkdown(markdown, 'README.md', names, { copyShell: true });
    // Each line but the last ends in a newline, or Firefox runs the commands together when they are copied.
    const line = (end: string, ...words: string[]) =>
      `<span class="cmd-line"><span class="ps" aria-hidden="true">$ </span>${words.map((word) => `<span class="nw">${word}</span>`).join(' ')}${end}</span>`;
    expect(html).toContain(line('\n', 'cd', 'codepail') + line('', 'python3', 'install.py', '--dry-run'));
    expect(html).toContain('data-copy="cd codepail\npython3 install.py --dry-run"');
    // Several commands get a head row, so the "$" reads as a terminal's.
    expect(html).toMatch(/<div class="block cmd"><div class="block-head"><span class="label">Terminal<\/span><button class="copy"[^>]*aria-label="Copy the 2 commands from cd codepail"/);
  });

  test('two shell blocks that would share a Copy button name stop the build', async () => {
    const markdown = '```sh\npython3 install.py\n```\n\nAgain:\n\n```sh\npython3 install.py\n```';
    await expect(renderMarkdown(markdown, 'README.md', names, { copyShell: true })).rejects.toThrow(/would both be named "the python3 install.py command"/);
  });

  test('a shell block that starts with a path has no words to name its Copy button, and stops the build', async () => {
    await expect(renderMarkdown('```sh\n./install.py\n```', 'README.md', names, { copyShell: true })).rejects.toThrow(/has no name/);
  });

  test('a long path in a shell block may wrap after a slash, never inside a name, and copies whole', async () => {
    const markdown = '```sh\ncd ~/.claude/skills/coordinate\n```';
    const { html } = await renderMarkdown(markdown, 'README.md', names, { copyShell: true });
    expect(html).toContain('<span class="nw">cd</span> <span class="nw">~/.claude/</span><wbr><span class="nw">skills/</span><wbr><span class="nw">coordinate</span>');
    expect(html).toContain('data-copy="cd ~/.claude/skills/coordinate"');
  });

  test('code blocks take keyboard focus, since long lines scroll, and have a name to announce', async () => {
    const { html } = await renderMarkdown('```text\nsome output\n```', 'README.md', names);
    expect(html).toMatch(/<pre[^>]*tabindex="0"/);
    expect(html).toMatch(/<pre[^>]*aria-label="Code"/);
    expect(html).not.toContain('style=');
  });

  test('inline code that may not fit a line breaks only between words and after slashes', async () => {
    const { html } = await renderMarkdown('Run `python3 install.py --dry-run` from `~/.claude/skills`, or `--dry-run`.', 'README.md', names);
    expect(html).toContain(
      '<code class="code-breaks"><span class="nw">python3</span> <span class="nw">install.py</span> <span class="nw">--dry-run</span></code>',
    );
    expect(html).toContain('<code class="code-breaks"><span class="nw">~/.claude/</span><wbr><span class="nw">skills</span></code>');
    expect(html).toContain('<code>--dry-run</code>');
  });

  test('raw HTML passes through for project files and shows as text for recordings', async () => {
    const markdown = 'Logs said <b>error</b> here.';
    expect(await renderInline(markdown, 'README.md', names)).toBe('Logs said <b>error</b> here.');
    expect(await renderInline(markdown, 'website/src/data/demos/ci/report.md', names, { rawHtml: false })).toBe(
      'Logs said &#x3C;b>error&#x3C;/b> here.',
    );
  });

  test('a table of up to five columns names each cell, for the rows it becomes on small screens', async () => {
    const markdown = '| File | Why no test fails |\n| --- | --- |\n| `install.py` | It checks only the exit code, not the folders it made. |';
    const { html } = await renderMarkdown(markdown, 'README.md', names);
    expect(html).toContain('<table class="md-table md-named">');
    // The column's name starts each cell; the Markdown copy of the page leaves it out.
    expect(html).toContain('<td class="md-in"><span class="md-th" data-md="skip">File</span> <code>install.py</code></td>');
    // A long cell puts its text under the name instead of beside it.
    expect(html).toContain('<td><span class="md-th" data-md="skip">Why no test fails</span> It checks only');
    expect(html).not.toContain('table-scroll');
    const wide = await renderMarkdown('| A | B | C | D |\n| --- | --- | --- | --- |\n| 1 | 2 | 3 | 4 |', 'README.md', names);
    expect(wide.html).toContain('<table class="md-table md-named md-wide">');
  });

  test('a table of more columns scrolls inside a labeled region', async () => {
    const markdown = '| A | B | C | D | E | F |\n| --- | --- | --- | --- | --- | --- |\n| 1 | 2 | 3 | 4 | 5 | 6 |';
    const { html } = await renderMarkdown(markdown, 'README.md', names);
    expect(html).toContain('class="table-scroll"');
    expect(html).toContain('aria-label="Table: A, B, C, D"');
    expect(html).not.toContain('md-th');
  });

  test('text stays as written, with no curly quotes added', async () => {
    expect(await renderInline("Don't \"quote\" -- me", 'README.md', names)).toBe('Don\'t "quote" -- me');
  });
});
