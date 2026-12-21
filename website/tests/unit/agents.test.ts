import { createHash } from 'node:crypto';
import { gunzipSync } from 'node:zlib';
import { describe, expect, test } from 'vitest';
import { gzip, sha256, skillArchives, tar } from '../../src/lib/agents/archive.ts';
import { DISCOVERY_SCHEMA, discoveryIndex } from '../../src/lib/agents/discovery.ts';
import { llmsTxt } from '../../src/lib/agents/llms.ts';
import { partsOrder } from '../../src/lib/content.ts';
import { getDemos } from '../../src/lib/demos.ts';
import { getRepository } from '../../src/lib/repo/index.ts';
import { readBytes } from '../../src/lib/repo/files.ts';
import { markdownPath, site } from '../../src/site.ts';

const repo = getRepository();

/** The entries of a tar, read the way tar reads them: name, mode, size and the checksum each header claims. */
function untar(bytes: Buffer): { name: string; mode: number; size: number; body: Buffer; checksumOk: boolean; magic: string }[] {
  const entries = [];
  let at = 0;
  while (at + 512 <= bytes.length) {
    const header = bytes.subarray(at, at + 512);
    if (header.every((byte) => byte === 0)) break;
    const text = (from: number, length: number) => header.subarray(from, from + length).toString('utf8').replace(/\0.*$/s, '');
    const size = parseInt(text(124, 12), 8);
    const claimed = parseInt(text(148, 8), 8);
    const actual = [...header].reduce((sum, byte, i) => sum + (i >= 148 && i < 156 ? 32 : byte), 0);
    entries.push({ name: text(0, 100), mode: parseInt(text(100, 8), 8), size, body: bytes.subarray(at + 512, at + 512 + size), checksumOk: claimed === actual, magic: text(257, 6) });
    at += 512 + Math.ceil(size / 512) * 512;
  }
  return entries;
}

describe('skill archives', () => {
  test('a tar holds each file with a valid ustar header, padded to whole blocks, then two empty blocks', () => {
    const bytes = tar([
      { name: 'SKILL.md', bytes: Buffer.from('# Hello\n'), executable: false },
      { name: 'scripts/run.py', bytes: Buffer.alloc(600, 'x'), executable: true },
    ]);
    expect(bytes.length % 512).toBe(0);
    expect(bytes.subarray(-1024).every((byte) => byte === 0)).toBe(true);
    const entries = untar(bytes);
    expect(entries.map(({ name, mode, size, checksumOk, magic }) => ({ name, mode, size, checksumOk, magic }))).toEqual([
      { name: 'SKILL.md', mode: 0o644, size: 8, checksumOk: true, magic: 'ustar' },
      { name: 'scripts/run.py', mode: 0o755, size: 600, checksumOk: true, magic: 'ustar' },
    ]);
  });

  test('a name too long for the header is refused rather than cut', () => {
    expect(() => tar([{ name: `${'a'.repeat(101)}.md`, bytes: Buffer.from(''), executable: false }])).toThrow(/100 bytes/);
  });

  test('gzip writes no time and marks the archive as made on Unix, so the bytes are the same on every machine', () => {
    const out = gzip(Buffer.from('same'));
    expect([...out.subarray(4, 8)]).toEqual([0, 0, 0, 0]);
    expect(out[9]).toBe(3);
    expect(gzip(Buffer.from('same')).equals(out)).toBe(true);
  });

  test("each skill's archive holds exactly the files of its folder, byte for byte, with SKILL.md at the root", () => {
    const archives = skillArchives(repo);
    expect(archives.map((archive) => archive.skill.name)).toEqual(repo.skills.map((skill) => skill.name));
    for (const { skill, bytes, file } of archives) {
      expect(file).toBe(`${skill.name}.tar.gz`);
      const entries = untar(gunzipSync(bytes));
      expect(entries.map((entry) => entry.name).sort()).toEqual(skill.files.map((f) => f.name).sort());
      expect(entries.some((entry) => entry.name === 'SKILL.md')).toBe(true);
      for (const entry of entries) {
        expect(entry.checksumOk).toBe(true);
        expect(entry.body.equals(Buffer.from(readBytes(repo.root, `skills/${skill.name}/${entry.name}`)))).toBe(true);
      }
    }
  });

  test('the digest is the SHA-256 of the archive as served', () => {
    for (const { bytes, digest } of skillArchives(repo)) {
      expect(digest).toBe(`sha256:${createHash('sha256').update(bytes).digest('hex')}`);
      expect(sha256(bytes)).toBe(digest);
    }
  });
});

describe('the Agent Skills discovery index', () => {
  const index = discoveryIndex(repo);

  test('names the schema and lists every skill once, with its description from SKILL.md', () => {
    expect(index.$schema).toBe(DISCOVERY_SCHEMA);
    expect(index.skills.map((entry) => entry.name)).toEqual(repo.skills.map((skill) => skill.name));
    for (const entry of index.skills) {
      expect(entry.description).toBe(repo.byName.get(entry.name)?.description);
      expect(entry.description.length).toBeLessThanOrEqual(1024);
    }
  });

  test("each entry is an archive at a URL relative to the index, with that archive's digest", () => {
    const digests = new Map(skillArchives(repo).map((archive) => [archive.file, archive.digest]));
    for (const entry of index.skills) {
      expect(entry.type).toBe('archive');
      expect(entry.url).toBe(`${entry.name}.tar.gz`);
      expect(entry.digest).toMatch(/^sha256:[0-9a-f]{64}$/);
      expect(entry.digest).toBe(digests.get(entry.url));
    }
  });
});

describe('llms.txt', () => {
  const text = llmsTxt(repo, getDemos());
  const sections = text.split(/^## /m).slice(1).map((part) => part.split('\n')[0]);
  const links = [...text.matchAll(/^- \[([^\]]+)\]\(([^)]+)\)/gm)].map((match) => ({ name: match[1] ?? '', url: match[2] ?? '' }));

  test('has the shape llmstxt.org describes: a title, a summary, notes, then link lists with Optional last', () => {
    expect(text.startsWith(`# ${site.name}\n\n> ${site.description}\n\n`)).toBe(true);
    expect(sections.at(-1)).toBe('Optional');
    expect(sections).toEqual(['Docs', 'Skills', 'Skills index', 'Optional']);
  });

  test("lists every skill's Markdown copy once, in parts-list order", () => {
    const skills = links.filter((link) => link.url.startsWith(`${site.url}/skills/`));
    expect(skills.map((link) => link.name)).toEqual(partsOrder(repo).map((skill) => skill.name));
    for (const link of skills) expect(link.url).toBe(new URL(markdownPath(`/skills/${link.name}`), site.url).href);
  });

  test('links only to absolute URLs, every page of this site by its Markdown copy', () => {
    for (const { url } of links) {
      const parsed = new URL(url);
      if (parsed.origin === site.url) expect(parsed.pathname).toMatch(/\.(md|txt|json)$/);
    }
  });

  test('says which skills can push and merge, and how to stop them earlier', () => {
    const publishers = repo.skills.filter((skill) => skill.catalog.reach === 'publishes');
    for (const skill of publishers) expect(text).toContain(`\`${skill.name}\``);
    expect(text).toContain('`local only`');
    expect(text).toContain('`leave PRs open`');
  });
});
