import { readFileSync } from 'node:fs';
import { describe, expect, test } from 'vitest';

/**
 * Below the token block of site.css (the first :root rule and the @supports block that holds the
 * dark values), every color is a role token: --bg, --surface, --ink and so on. A role has a light
 * and a dark value; a brand color has one. A rule written with var(--oxide) passes in light and is
 * 1.7:1 on the dark page, and nothing else would catch it. Ported from the design prototype's
 * check_tokens.py.
 */

const BRAND = /--(?:oxide|signal|enamel|paper|iron|gray)(?:-\d+)?(?![\w-])|--surface-dark(?![\w-])/;
const HEX = /#[0-9a-fA-F]{3,8}(?![\w-])/;
const FUNC = /(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/;
const THEME = /(?<![\w-])light-dark\(/;
const WORD = /(?<![\w-])(?:white|black|red|green|blue|orange|yellow|gray|grey|silver|maroon|navy|purple|pink|brown)(?![\w-])/i;
// Print may use plain black and white.
const PRINT_OK = /#(?:fff|000|ffffff|000000)(?![\w-])|(?<![\w-])(?:white|black)(?![\w-])/gi;
const TOKENS_START = '@supports (color: light-dark(';

/** Comments blanked out, newlines kept, so line numbers hold. */
const stripComments = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, (comment) => comment.replace(/[^\n]/g, ' '));

/** One message for each color written below the token block. */
function colorsOutsideTokens(css: string): string[] {
  const text = stripComments(css);
  const start = text.indexOf(TOKENS_START);
  if (start < 0) return ['the token block, @supports (color: light-dark(...)), was not found'];
  let depth = 0;
  let end = -1;
  for (let i = text.indexOf('{', start); i < text.length; i++) {
    if (text[i] === '{') depth++;
    else if (text[i] === '}' && --depth === 0) {
      end = i + 1;
      break;
    }
  }
  if (end < 0) return ['the token block is not closed'];

  const problems: string[] = [];
  const stack: string[] = [];
  let line = text.slice(0, end).split('\n').length;
  let bufStart = end;
  let bufLine = line;
  const declaration = (decl: string, at: number) => {
    const top = stack.at(-1);
    if (!decl.includes(':') || top === undefined || /^@(?:media|supports|layer|container)\b/.test(top)) return;
    const colon = decl.indexOf(':');
    const prop = decl.slice(0, colon).trim();
    const value = decl.slice(colon + 1).replace(/url\([^)]*\)/g, '');
    const where = `site.css line ${at}: ${prop}`;
    const brand = BRAND.exec(decl);
    if (brand !== null) problems.push(`${where} uses the brand color ${brand[0]}; use a role token`);
    if (THEME.test(value)) problems.push(`${where} uses light-dark(); put the pair in the token block`);
    const inPrint = stack.some((group) => group.startsWith('@media') && group.includes('print'));
    const raw = inPrint ? value.replace(PRINT_OK, '') : value;
    for (const [pattern, what] of [[HEX, 'a raw color'], [FUNC, 'a raw color'], [WORD, 'a color word']] as const) {
      const found = pattern.exec(raw);
      if (found !== null) problems.push(`${where} uses ${what} (${found[0].replace(/\($/, '')}); use a role token`);
    }
  };
  for (let i = end; i < text.length; i++) {
    const c = text[i];
    if (c === '\n') line++;
    if (c === '{' || c === '}' || c === ';') {
      const chunk = text.slice(bufStart, i).trim();
      if (c === '{') stack.push(chunk);
      else {
        if (chunk !== '') declaration(chunk, bufLine);
        if (c === '}') stack.pop();
      }
      bufStart = i + 1;
      bufLine = line;
    } else if (text.slice(bufStart, i).trim() === '') {
      bufLine = line;
    }
  }
  return problems;
}

const TOKENS = ':root { --bg: var(--paper); }\n@supports (color: light-dark(#000, #fff)) { :root { --bg: light-dark(var(--paper), var(--iron)); } }\n';

describe('site.css colors', () => {
  test('below the token block, every color is a role token', () => {
    expect(colorsOutsideTokens(readFileSync(new URL('../../src/styles/site.css', import.meta.url), 'utf8'))).toEqual([]);
  });

  test('the check catches a brand color, a raw color, a color word and light-dark() below the block', () => {
    const problems = colorsOutsideTokens(
      `${TOKENS}.a { color: var(--oxide); }\n.b { border-color: #6B2B20; }\n.c { background: rgb(0 0 0); }\n.d { color: white; }\n.e { color: light-dark(red, blue); }\n.f { color: var(--gray-3); }\n@media (min-width: 9px) { .g { outline-color: oklch(50% 0 0); } }\n.h { fill: var(--surface-dark); }\n`,
    );
    expect(problems.map((p) => p.replace(/ \(.*$|;.*$/, ''))).toEqual([
      'site.css line 3: color uses the brand color --oxide',
      'site.css line 4: border-color uses a raw color',
      'site.css line 5: background uses a raw color',
      'site.css line 6: color uses a color word',
      'site.css line 7: color uses light-dark()',
      'site.css line 7: color uses a color word',
      'site.css line 8: color uses the brand color --gray-3',
      'site.css line 9: outline-color uses a raw color',
      'site.css line 10: fill uses the brand color --surface-dark',
    ]);
  });

  test('the check lets through role tokens, system colors, comments and black and white in print', () => {
    expect(
      colorsOutsideTokens(
        `${TOKENS}/* var(--oxide) #fff */\n.a { color: var(--ink); border: 1px solid CanvasText; background: transparent; fill: currentColor; }\n.b { background: url("#x"); }\n@media print { :root { --bg: #fff; --ink: black; } }\n.grid-gray { color: var(--ink-2); }\n`,
      ),
    ).toEqual([]);
  });

  test('without its token block the stylesheet is refused', () => {
    expect(colorsOutsideTokens('.a { color: var(--ink); }')).toEqual(['the token block, @supports (color: light-dark(...)), was not found']);
  });
});
