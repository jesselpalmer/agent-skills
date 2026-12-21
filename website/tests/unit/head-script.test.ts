import { createHash } from 'node:crypto';
import { describe, expect, test } from 'vitest';
import { ENHANCED, HEAD_SCRIPT, OTHER_SYNTAXES, SYNTAX_KEY } from '../../src/lib/head-script.ts';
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

  /** Runs the script against a stand-in page, and returns what it did. */
  function run(saved: string | null, storage = true) {
    const classes = new Set<string>();
    const attributes = new Map<string, string>();
    const listeners = new Map<string, () => void>();
    const documentElement = {
      classList: { add: (name: string) => classes.add(name), remove: (name: string) => classes.delete(name) },
      setAttribute: (name: string, value: string) => attributes.set(name, value),
      hasAttribute: (name: string) => attributes.has(name),
    };
    const document = { documentElement, addEventListener: (type: string, listener: () => void) => listeners.set(type, listener) };
    const localStorage = {
      getItem: (key: string) => {
        if (!storage) throw new Error('storage is off');
        return key === SYNTAX_KEY ? saved : null;
      },
    };
    new Function('document', 'localStorage', HEAD_SCRIPT)(document, localStorage);
    return { classes, attributes, listeners };
  }

  test('marks the page as scripted and applies a saved prompt form, and nothing else', () => {
    for (const id of OTHER_SYNTAXES) {
      const page = run(id);
      expect([...page.classes]).toEqual(['js']);
      expect(Object.fromEntries(page.attributes)).toEqual({ 'data-syn': id });
    }
    for (const saved of [null, 'slash', 'other', '"><script>']) {
      const page = run(saved);
      expect([...page.classes]).toEqual(['js']);
      expect(page.attributes.size).toBe(0);
    }
    // Storage that throws, as in some private modes, leaves the default form.
    const page = run('dollar', false);
    expect([...page.classes]).toEqual(['js']);
    expect(page.attributes.size).toBe(0);
  });

  test('takes the page back to its layout without scripts if the site script never enhanced it', () => {
    const failed = run(null);
    expect([...failed.listeners.keys()]).toEqual(['DOMContentLoaded']);
    failed.listeners.get('DOMContentLoaded')?.();
    expect([...failed.classes]).toEqual([]);

    const enhanced = run(null);
    enhanced.attributes.set(ENHANCED, '');
    enhanced.listeners.get('DOMContentLoaded')?.();
    expect([...enhanced.classes]).toEqual(['js']);
  });
});
