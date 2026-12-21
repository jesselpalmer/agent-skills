import { readFileSync } from 'node:fs';
import { describe, expect, test } from 'vitest';

/**
 * Below the token block of site.css (the first :root rule and the @supports block that holds the
 * dark values), every color is a role token: --bg, --surface, --ink and so on. A role has a light
 * and a dark value, unless SAME_IN_BOTH lists it; a brand color has one. A rule written with
 * var(--oxide) passes in light and is 1.7:1 on the dark page. axe catches that only in visible text; this also catches borders, fills
 * and hover states. Ported from the design prototype's check_tokens.py.
 */

const BRAND = /--(?:oxide|signal|enamel|paper|iron|gray)(?:-\d+)?(?![\w-])|--surface-dark(?![\w-])/;
const HEX = /#[0-9a-fA-F]{3,8}(?![\w-])/;
const FUNC = /(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/;
const THEME = /(?<![\w-])light-dark\(/;
/** The 148 color names of CSS Color 4. transparent and currentColor are not colors of their own. */
const NAMED = [
  'aliceblue', 'antiquewhite', 'aqua', 'aquamarine', 'azure', 'beige', 'bisque', 'black',
  'blanchedalmond', 'blue', 'blueviolet', 'brown', 'burlywood', 'cadetblue', 'chartreuse',
  'chocolate', 'coral', 'cornflowerblue', 'cornsilk', 'crimson', 'cyan', 'darkblue', 'darkcyan',
  'darkgoldenrod', 'darkgray', 'darkgreen', 'darkgrey', 'darkkhaki', 'darkmagenta',
  'darkolivegreen', 'darkorange', 'darkorchid', 'darkred', 'darksalmon', 'darkseagreen',
  'darkslateblue', 'darkslategray', 'darkslategrey', 'darkturquoise', 'darkviolet', 'deeppink',
  'deepskyblue', 'dimgray', 'dimgrey', 'dodgerblue', 'firebrick', 'floralwhite', 'forestgreen',
  'fuchsia', 'gainsboro', 'ghostwhite', 'gold', 'goldenrod', 'gray', 'green', 'greenyellow',
  'grey', 'honeydew', 'hotpink', 'indianred', 'indigo', 'ivory', 'khaki', 'lavender',
  'lavenderblush', 'lawngreen', 'lemonchiffon', 'lightblue', 'lightcoral', 'lightcyan',
  'lightgoldenrodyellow', 'lightgray', 'lightgreen', 'lightgrey', 'lightpink', 'lightsalmon',
  'lightseagreen', 'lightskyblue', 'lightslategray', 'lightslategrey', 'lightsteelblue',
  'lightyellow', 'lime', 'limegreen', 'linen', 'magenta', 'maroon', 'mediumaquamarine',
  'mediumblue', 'mediumorchid', 'mediumpurple', 'mediumseagreen', 'mediumslateblue',
  'mediumspringgreen', 'mediumturquoise', 'mediumvioletred', 'midnightblue', 'mintcream',
  'mistyrose', 'moccasin', 'navajowhite', 'navy', 'oldlace', 'olive', 'olivedrab', 'orange',
  'orangered', 'orchid', 'palegoldenrod', 'palegreen', 'paleturquoise', 'palevioletred',
  'papayawhip', 'peachpuff', 'peru', 'pink', 'plum', 'powderblue', 'purple', 'rebeccapurple',
  'red', 'rosybrown', 'royalblue', 'saddlebrown', 'salmon', 'sandybrown', 'seagreen', 'seashell',
  'sienna', 'silver', 'skyblue', 'slateblue', 'slategray', 'slategrey', 'snow', 'springgreen',
  'steelblue', 'tan', 'teal', 'thistle', 'tomato', 'turquoise', 'violet', 'wheat', 'white',
  'whitesmoke', 'yellow', 'yellowgreen',
];
const WORD = new RegExp(String.raw`(?<![\w-])(?:${NAMED.join('|')})(?![\w-])`, 'i');
/** Quoted strings, such as font names and content, which hold words rather than colors. */
const STRING = /(["'])(?:\\.|(?!\1)[^\\])*\1/g;
/**
 * Roles that keep one value in both themes on purpose: the grip (signal), the band and its text
 * (oxide and enamel), and the boxes inside a panel (gray-3 reads on both surfaces).
 */
const SAME_IN_BOTH = new Set(['--mark', '--band', '--on-band', '--rule-3']);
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
    const value = decl.slice(colon + 1).replace(/url\([^)]*\)/g, '').replace(STRING, '""');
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

/**
 * One message for each role token whose light value is a color (a brand color or a raw one) and
 * which has no dark value in the token block, unless it is one of SAME_IN_BOTH, and for any rule
 * above the block that is not :root: the color check reads only what is below the block, so such
 * a rule could use any color unseen. Brand tokens, such as --oxide, are colors and need no pair.
 */
function rolesWithoutDarkValue(css: string): string[] {
  const text = stripComments(css);
  const start = text.indexOf(TOKENS_START);
  if (start < 0) return ['the token block, @supports (color: light-dark(...)), was not found'];
  const above = text.slice(0, start);
  const problems = [...above.matchAll(/(?:^|[;{}])\s*([^;{}@]+?)\s*\{/g)]
    .map((m) => (m[1] ?? '').trim())
    .filter((selector) => selector !== ':root')
    .map((selector) => `${selector} is above the token block, where only :root rules belong`);
  // Every :root above the block, those inside @media included, sets light values.
  const light = [...above.matchAll(/:root\s*\{([^}]*)\}/g)].map((m) => m[1] ?? '').join(';');
  const dark = /:root\s*\{([^}]*)\}/.exec(text.slice(start))?.[1] ?? '';
  const paired = new Set([...dark.matchAll(/(--[\w-]+)\s*:\s*light-dark\(/g)].map((m) => m[1]));
  const isColor = (value: string) => BRAND.test(value) || HEX.test(value) || FUNC.test(value) || WORD.test(value.replace(STRING, ''));
  for (const [, name = '', value = ''] of light.matchAll(/(--[\w-]+)\s*:\s*([^;]+)/g)) {
    if (BRAND.test(name) || !isColor(value) || paired.has(name) || SAME_IN_BOTH.has(name)) continue;
    problems.push(`${name} is ${value.trim()} in light and has no dark value: give it light-dark() in the token block`);
  }
  return problems;
}

const TOKENS = ':root { --bg: var(--paper); }\n@supports (color: light-dark(#000, #fff)) { :root { --bg: light-dark(var(--paper), var(--iron)); } }\n';

describe('site.css colors', () => {
  test('below the token block, every color is a role token', () => {
    expect(colorsOutsideTokens(readFileSync(new URL('../../src/styles/site.css', import.meta.url), 'utf8'))).toEqual([]);
  });

  test('every code chip has a color to fall back on, for a box that sets no --code-chip', () => {
    const text = stripComments(readFileSync(new URL('../../src/styles/site.css', import.meta.url), 'utf8'));
    const uses = [...text.matchAll(/var\(\s*--code-chip\s*([,)])/g)];
    expect(uses.length).toBeGreaterThan(1);
    const bare = uses.filter((use) => use[1] === ')').map((use) => `site.css line ${text.slice(0, use.index).split('\n').length}`);
    expect(bare).toEqual([]);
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

  test('the check reads every CSS color name, and not the words in strings', () => {
    expect(colorsOutsideTokens(`${TOKENS}.a { color: crimson; }\n.b { font-family: 'Tan Sans', serif; content: "red"; }\n`)).toEqual([
      expect.stringMatching(/^site\.css line 3: color uses a color word \(crimson\)/),
    ]);
  });

  test('every role token whose light value is a brand color has a dark value, or keeps one on purpose', () => {
    expect(rolesWithoutDarkValue(readFileSync(new URL('../../src/styles/site.css', import.meta.url), 'utf8'))).toEqual([]);
  });

  test('the check catches a role with no dark value, and a rule above the block that is not :root', () => {
    const css = ':root { --bg: var(--paper); --hover: var(--oxide); --mark: var(--signal); --gap: 24px; }\n.x { color: var(--ink); }\n@media (min-width: 9px) { :root { --gap: 32px; } }\n@supports (color: light-dark(#000, #fff)) { :root { --bg: light-dark(var(--paper), var(--iron)); } }\n';
    expect(rolesWithoutDarkValue(css)).toEqual([
      '.x is above the token block, where only :root rules belong',
      '--hover is var(--oxide) in light and has no dark value: give it light-dark() in the token block',
    ]);
  });

  test('the check reads raw colors, every :root above the block, and a last value with no semicolon', () => {
    const css =
      ':root { --oxide: #6B2B20; --bg: var(--paper); --raw: #6B2B20; --font: "Tan Sans", serif; --word: crimson }\n@media (min-width: 9px) { :root { --wide: var(--oxide) } }\n@supports (color: light-dark(#000, #fff)) { :root { --bg: light-dark(var(--paper), var(--iron)); } }\n';
    expect(rolesWithoutDarkValue(css).map((p) => p.replace(/ in light.*$/, ''))).toEqual(['--raw is #6B2B20', '--word is crimson', '--wide is var(--oxide)']);
  });

  test('without its token block the stylesheet is refused', () => {
    expect(colorsOutsideTokens('.a { color: var(--ink); }')).toEqual(['the token block, @supports (color: light-dark(...)), was not found']);
  });
});
