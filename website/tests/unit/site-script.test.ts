import { readFileSync } from 'node:fs';
import { describe, expect, test } from 'vitest';

/**
 * If a step of the client script fails, fallBack aborts one signal to take off every listener the
 * steps before it added (src/scripts/site.ts). A listener added without that signal would stay on a
 * page that went back to its layout without scripts, and act on controls that are gone.
 */
describe('the client script', () => {
  const source = readFileSync('src/scripts/site.ts', 'utf8');

  /** Each addEventListener call, from its name to the parenthesis that closes it. */
  function listenerCalls(): string[] {
    return [...source.matchAll(/\.addEventListener\(/g)].map((match) => {
      let end = match.index + match[0].length;
      for (let depth = 1; depth > 0 && end < source.length; end += 1) {
        if (source[end] === '(') depth += 1;
        else if (source[end] === ')') depth -= 1;
      }
      return source.slice(match.index, end);
    });
  }

  test('adds every listener with the signal that fallBack aborts', () => {
    const calls = listenerCalls();
    expect(calls.length).toBeGreaterThan(10);
    expect(calls.filter((call) => !/\{[^{}]*\bsignal\b[^{}]*\}\s*\)$/.test(call))).toEqual([]);
  });
});
