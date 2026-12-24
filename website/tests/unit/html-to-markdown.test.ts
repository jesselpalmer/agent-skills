import { fromHtml } from 'hast-util-from-html';
import { describe, expect, test } from 'vitest';
import { pageMarkdown } from '../../src/lib/agents/html-to-markdown.ts';

/** Every page on this test site has a Markdown copy but /no-copy. */
const copies: Readonly<Record<string, string>> = { '/': '/index.md', '/start': '/start.md', '/skills/ci': '/skills/ci.md' };

function md(main: string, page = 'https://codepail.dev/start'): string {
  const tree = fromHtml(`<!doctype html><html><head><title>t</title></head><body><header><a href="/">Home</a></header><main>${main}</main><footer>Made by someone</footer></body></html>`);
  return pageMarkdown(tree, { page: new URL(page), twin: (pathname) => copies[pathname] });
}

describe('what a Markdown copy keeps', () => {
  test("only the page's <main>, as headings, paragraphs and lists", () => {
    expect(md('<h1>Get started</h1><p class="lead">Three steps.</p><ul><li>One</li><li>Two</li></ul><ol start="4"><li>Four</li><li>Five</li></ol>')).toBe(
      '# Get started\n\nThree steps.\n\n- One\n- Two\n\n4. Four\n5. Five\n',
    );
  });

  test('a page without <main> is an error', () => {
    const tree = fromHtml('<p>No main here.</p>');
    expect(() => pageMarkdown(tree, { page: new URL('https://codepail.dev/x'), twin: () => undefined })).toThrow(/no <main>/);
  });

  test('controls, drawings, navigation and anything hidden are left out', () => {
    const html = [
      '<p>Kept<button type="button">Copy</button></p>',
      '<fieldset><legend>Your agent</legend><label><input type="radio"> Codex</label></fieldset>',
      '<nav aria-label="On this page"><a href="#a">A</a></nav>',
      '<p>Mark <svg><title>glyph</title></svg>here</p>',
      '<p hidden>Hidden</p>',
      '<p data-md="skip">Only on screen</p>',
      '<p>Arrow<span aria-hidden="true">↗</span></p>',
    ].join('');
    expect(md(html)).toBe('Kept\n\nMark here\n\nArrow\n');
  });

  test('a separator hidden from screen readers stays between the links it separates', () => {
    expect(md('<p><a href="/">Home</a> <span aria-hidden="true">·</span> <a href="https://example.com/">Elsewhere</a></p>')).toBe(
      '[Home](https://codepail.dev/index.md) · [Elsewhere](https://example.com/)\n',
    );
  });

  test('of a prompt in three forms, only the /name form is kept', () => {
    const prompt = '<code class="prompt"><span class="syn syn-slash"><b>/ci</b> Why?</span><span class="syn syn-dollar" data-md="skip"><b>$ci</b> Why?</span><span class="syn syn-name" data-md="skip">Use the <b>ci</b> skill: Why?</span></code>';
    expect(md(`<div class="prompt-line">${prompt}<button>Copy</button></div>`)).toBe('`/ci Why?`\n');
  });
});

describe('text', () => {
  test('Markdown characters in prose are escaped, and code keeps them', () => {
    expect(md('<p>Use *stars*, [brackets] and snake_case in <code>a_b*c</code>.</p>')).toBe(
      'Use \\*stars\\*, \\[brackets\\] and snake\\_case in `a_b*c`.\n',
    );
  });

  test('a code span holds backticks with a longer fence', () => {
    expect(md('<p><code>say `hi`</code></p>')).toBe('`` say `hi` ``\n');
  });

  test('a paragraph that would read as a list, heading or quote is escaped', () => {
    expect(md('<p>2. Build the change</p><p># not a heading</p><p>- not an item</p>')).toBe('2\\. Build the change\n\n\\# not a heading\n\n\\- not an item\n');
  });

  test('a paragraph that would open a code fence is escaped', () => {
    expect(md('<p>~~~ not a fence</p>')).toBe('\\~~~ not a fence\n');
  });

  test('an ampersand that would start a character reference is escaped, others are not', () => {
    expect(md('<p>Write &amp;copy; or &amp;#169; for the sign, and R&amp;D stays.</p>')).toBe('Write \\&copy; or \\&#169; for the sign, and R&D stays.\n');
  });

  test('elements laid out apart on screen get a space, punctuation does not', () => {
    expect(md('<p><span class="yn label">Does</span><span>Merge</span></p><p><code>ci</code><span class="vh">, read-only;</span></p>')).toBe(
      '**Does** Merge\n\n`ci`, read-only;\n',
    );
  });

  test('labels are bold, asides go in parentheses, and bold is never nested', () => {
    expect(md('<p><span class="label">Not for</span> Ordinary edits.</p><p><b>Item <span class="label">2.2</span></b></p><p>Rank work. <span class="c-reach">Read-only</span></p>')).toBe(
      '**Not for** Ordinary edits.\n\n**Item 2.2**\n\nRank work. (Read-only)\n',
    );
  });

  test('a line break inside a paragraph stays a hard break', () => {
    expect(md('<p>First<br>second</p>')).toBe('First\\\nsecond\n');
  });
});

describe('links', () => {
  test("a page on this site leads to its Markdown copy, keeping the fragment", () => {
    expect(md('<p><a href="/skills/ci#rules">ci rules</a> and <a href="/">home</a></p>')).toBe(
      '[ci rules](https://codepail.dev/skills/ci.md#rules) and [home](https://codepail.dev/index.md)\n',
    );
  });

  test('a link within the page leads to the same place in its copy', () => {
    expect(md('<p><a href="#compatibility">Compatibility</a></p>')).toBe('[Compatibility](https://codepail.dev/start.md#compatibility)\n');
  });

  test('a page without a copy, a file and an outside link keep their URLs, made absolute', () => {
    expect(md('<p><a href="/no-copy">x</a> <a href="/llms.txt">y</a> <a href="https://github.com/jesselpalmer/codepail">z</a></p>')).toBe(
      '[x](https://codepail.dev/no-copy) [y](https://codepail.dev/llms.txt) [z](https://github.com/jesselpalmer/codepail)\n',
    );
  });

  test('a link with nothing readable in it is left out', () => {
    expect(md('<p>Logo <a href="/"><svg></svg></a></p>')).toBe('Logo\n');
  });
});

describe('blocks', () => {
  test('shell commands on .cmd-lines become one sh block, without their "$ "', () => {
    const block = '<div class="block cmd"><div class="block-head"><span class="label">Terminal</span><button>Copy</button></div><pre><code><span class="cmd-line"><span class="ps" aria-hidden="true">$ </span>git pull</span><span class="cmd-line"><span class="ps" aria-hidden="true">$ </span>python3 install.py</span></code></pre></div>';
    expect(md(block)).toBe('```sh\ngit pull\npython3 install.py\n```\n');
    // As the site writes them, each line but the last holds its own newline.
    expect(md(block.replace('git pull</span>', 'git pull\n</span>'))).toBe('```sh\ngit pull\npython3 install.py\n```\n');
  });

  test("recorded output says whose it is, and a fenced block in it doesn't end the code block early", () => {
    const block = '<div class="block out"><div class="block-head"><code class="block-cmd"><span class="ps" aria-hidden="true">$ </span>cat notes.md</code></div><pre><code>```sh\nls\n```</code></pre></div>';
    expect(md(block)).toBe('Output of `cat notes.md`:\n\n````text\n```sh\nls\n```\n````\n');
  });

  test('a fence is longer than any line in the block that could close it, indented up to three spaces', () => {
    expect(md('<pre><code>   ````\nstill code\n</code></pre>')).toBe('`````text\n   ````\nstill code\n`````\n');
  });

  test('a block head that says only Terminal is left out, one that says more is kept', () => {
    const block = (label: string) => `<div class="block cmd"><div class="block-head"><span class="label">${label}</span><button>Copy</button></div><pre><code><span class="cmd-line"><span class="ps" aria-hidden="true">$ </span>git pull</span></code></pre></div>`;
    expect(md(block('Terminal'))).toBe('```sh\ngit pull\n```\n');
    expect(md(block('Terminal, in your clone'))).toBe('**Terminal, in your clone**\n\n```sh\ngit pull\n```\n');
  });

  test('a code block keeps the language it names', () => {
    expect(md('<pre><code class="language-yaml">name: ci\n</code></pre>')).toBe('```yaml\nname: ci\n```\n');
  });

  test('a file listing becomes a Markdown block, one line per numbered line', () => {
    const listing = '<div class="listing"><span class="ln" aria-hidden="true">1</span><span class="lt">---</span><span class="ln" aria-hidden="true">2</span><span class="lt">\u00a0</span><span class="ln" aria-hidden="true">3</span><span class="lt"># CI</span></div>';
    expect(md(listing)).toBe('```markdown\n---\n\n# CI\n```\n');
  });

  test('a description list puts each term in bold, on its own line when its description has several blocks', () => {
    const dl = '<dl><div><dt>Status</dt><dd>Pre-release.</dd></div><div><dt>Gaps</dt><dd><ul><li>One</li><li>Two</li></ul></dd></div></dl>';
    expect(md(dl)).toBe('**Status:** Pre-release.\n\n**Gaps**\n\n- One\n- Two\n');
  });

  test('a disclosure shows its summary, then what it holds', () => {
    expect(md('<details><summary><span class="label">Output</span> See the real run<span class="tog" aria-hidden="true"></span></summary><div><p>Inside.</p></div></details>')).toBe(
      '**Output** See the real run\n\nInside.\n',
    );
  });

  test('a list item with several blocks indents them under its marker', () => {
    expect(md('<ol><li><p>Look first</p><pre><code><span class="cmd-line">ls</span></code></pre></li><li>Install</li></ol>')).toBe(
      '1. Look first\n\n   ```sh\n   ls\n   ```\n\n2. Install\n',
    );
  });

  test('a quote keeps its paragraphs', () => {
    expect(md('<blockquote><p>One.</p><p>Two.</p></blockquote>')).toBe('> One.\n>\n> Two.\n');
  });

  test('an element marked data-md="h3" becomes a heading', () => {
    expect(md('<details><summary data-md="h3"><span class="c-no">1.1</span><span class="c-name"><code>triage</code></span></summary><p>Body</p></details>')).toBe(
      '### 1.1 `triage`\n\nBody\n',
    );
  });
});

describe('tables', () => {
  test('a table keeps its caption, header and rows, and a row that spans the table names its group', () => {
    const table = [
      '<table><caption>Checks by agent.</caption>',
      '<thead><tr><th>Agent</th><th>Result</th></tr></thead>',
      '<tbody><tr><th colspan="2"><span class="tbl-group-name">Checked</span> <span>All three.</span></th></tr>',
      '<tr><th><b>Codex</b></th><td><ul><li>a | b</li><li>c</li></ul></td></tr></tbody></table>',
    ].join('');
    expect(md(table)).toBe('Checks by agent.\n\n| Agent | Result |\n| --- | --- |\n| **Checked: All three.** |  |\n| **Codex** | a \\| b; c |\n');
  });
});
