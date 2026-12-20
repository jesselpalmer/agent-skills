import { createHash } from 'node:crypto';
import { describe, expect, test } from 'vitest';
import { HEAD_SCRIPT, OTHER_SYNTAXES, SYNTAX_KEY } from '../../src/lib/head-script.ts';
import { policiesFor } from '../../src/lib/site-analytics.ts';
import vercel from '../../vercel.json';

describe('the inline head script', () => {
  test("is allowed by its hash in the production policy, and is the policy's only inline script", () => {
    const hash = createHash('sha256').update(HEAD_SCRIPT, 'utf8').digest('base64');
    const [policy = ''] = policiesFor(vercel, 'codepail.dev');
    const scriptSrc = policy
      .split(';')
      .map((part) => part.trim().split(/\s+/))
      .find(([name]) => name === 'script-src');
    expect(scriptSrc).toBeDefined();
    expect(scriptSrc?.filter((source) => source.startsWith("'sha256-"))).toEqual([`'sha256-${hash}'`]);
    expect(scriptSrc).not.toContain("'unsafe-inline'");
  });

  test('marks the page as scripted and applies a saved prompt form, and nothing else', () => {
    const html = { classes: new Set<string>(), attributes: new Map<string, string>() };
    const run = (saved: string | null, storage = true) => {
      html.classes.clear();
      html.attributes.clear();
      const documentElement = {
        classList: { add: (name: string) => html.classes.add(name) },
        setAttribute: (name: string, value: string) => html.attributes.set(name, value),
      };
      const localStorage = {
        getItem: (key: string) => {
          if (!storage) throw new Error('storage is off');
          return key === SYNTAX_KEY ? saved : null;
        },
      };
      new Function('document', 'localStorage', HEAD_SCRIPT)({ documentElement }, localStorage);
    };
    for (const id of OTHER_SYNTAXES) {
      run(id);
      expect([...html.classes]).toEqual(['js']);
      expect(Object.fromEntries(html.attributes)).toEqual({ 'data-syn': id });
    }
    for (const saved of [null, 'slash', 'other', '"><script>']) {
      run(saved);
      expect([...html.classes]).toEqual(['js']);
      expect(html.attributes.size).toBe(0);
    }
    // Storage that throws, as in some private modes, leaves the default form.
    run('dollar', false);
    expect([...html.classes]).toEqual(['js']);
    expect(html.attributes.size).toBe(0);
  });
});
