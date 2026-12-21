import { readFileSync } from 'node:fs';
import { describe, expect, test } from 'vitest';

/**
 * If a step of the client script fails, fallBack aborts one signal to take off every listener the
 * steps before it added (src/scripts/site.ts). A listener added without that signal would stay on a
 * page that went back to its layout without scripts, and act on controls the page no longer shows.
 */
describe('the client script', () => {
  const source = readFileSync('src/scripts/site.ts', 'utf8');

  /** Each addEventListener call in a text, from its name to the parenthesis that closes it, on an object or alone. */
  function listenerCalls(text: string): string[] {
    return [...text.matchAll(/\baddEventListener\(/g)].map((match) => {
      let end = match.index + match[0].length;
      for (let depth = 1; depth > 0 && end < text.length; end += 1) {
        if (text[end] === '(') depth += 1;
        else if (text[end] === ')') depth -= 1;
      }
      return text.slice(match.index, end);
    });
  }

  /**
   * Whether a call passes enhancing's signal: `signal` written alone in the options it ends with,
   * such as `{ signal }` or `{ capture: true, signal }`, not `{ signal: other }`. A trailing comma
   * may follow the options, as when each argument has a line of its own.
   */
  const hasSignal = (call: string) => /[{,]\s*signal\s*[,}]/.test(/\{[^{}]*\}\s*,?\s*\)$/.exec(call)?.[0] ?? '');

  test('adds every listener with the signal that fallBack aborts', () => {
    const calls = listenerCalls(source);
    expect(calls.length).toBeGreaterThan(10);
    expect(calls.filter((call) => !hasSignal(call))).toEqual([]);
  });

  test('would find a listener added without the signal, or with another one', () => {
    const calls = listenerCalls(
      [
        'addEventListener("a", f);',
        'doc.addEventListener("b", f, { signal: other });',
        'doc.addEventListener("c", f, { signals });',
        'doc.addEventListener("d", f, { signal });',
        'doc.addEventListener("e", () => { go(); }, { capture: true, signal });',
        'doc.addEventListener(\n  "f",\n  f,\n  { signal },\n);',
      ].join('\n'),
    );
    expect(calls.map(hasSignal)).toEqual([false, false, false, true, true, true]);
  });
});
