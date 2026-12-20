import { readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, test } from 'vitest';
import { parse } from 'yaml';
import { REPOSITORY_INPUTS } from '../../src/lib/repo/inputs.ts';

/**
 * The repository files the site is built from (src/lib/repo/inputs.ts) must each start a build:
 * otherwise a change to one passes its own pull request and stops the next one that touches the site.
 */
const repo = path.resolve('..');
const isFolder = (input: string) => statSync(path.join(repo, input)).isDirectory();
const workflow = parse(readFileSync(path.join(repo, '.github', 'workflows', 'website.yml'), 'utf8')) as { on: Record<string, { paths?: string[] } | null> };
const vercel = JSON.parse(readFileSync('vercel.json', 'utf8')) as { ignoreCommand: string };

describe('a change to anything the site is built from', () => {
  test('names files and folders that exist', () => {
    for (const input of REPOSITORY_INPUTS) expect(() => statSync(path.join(repo, input)), input).not.toThrow();
  });

  test('runs the website workflow, on a push to main and on a pull request', () => {
    for (const event of ['push', 'pull_request']) {
      const paths = workflow.on[event]?.paths ?? [];
      expect(paths, event).toContain('website/**');
      for (const input of REPOSITORY_INPUTS) expect(paths, event).toContain(isFolder(input) ? `${input}/**` : input);
    }
  });

  test('deploys again on Vercel', () => {
    const compared = / -- (.+?) \|\| exit 1$/.exec(vercel.ignoreCommand)?.[1]?.split(' ') ?? [];
    expect(compared).toContain('.');
    for (const input of REPOSITORY_INPUTS) expect(compared).toContain(`../${input}`);
  });
});
