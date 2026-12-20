import { createHash } from 'node:crypto';
import { statSync } from 'node:fs';
import path from 'node:path';
import { gzipSync } from 'node:zlib';
import { readBytes } from '../repo/files.ts';
import type { Repository, Skill } from '../repo/index.ts';

/**
 * Each skill as a .tar.gz with its SKILL.md at the root, for agents and tools that install skills
 * from a site: the Agent Skills discovery index (index.ts in this folder) lists each archive with its
 * SHA-256 digest. The archives are reproducible: files in path order, no folders, links or owners,
 * every time set to zero, so the same skill folder always gives the same bytes and the same digest.
 */

const BLOCK = 512;

function field(header: Buffer, offset: number, length: number, value: string): void {
  const bytes = Buffer.from(value, 'utf8');
  if (bytes.length > length) throw new Error(`A tar header field of ${length} bytes can't hold "${value}".`);
  bytes.copy(header, offset);
}

/** A number in a tar header: octal digits, zero-padded, ending in NUL. */
function octal(header: Buffer, offset: number, length: number, value: number): void {
  field(header, offset, length, `${value.toString(8).padStart(length - 1, '0')}\0`);
}

/** One ustar header for a regular file. */
function header(name: string, size: number, mode: number): Buffer {
  if (Buffer.byteLength(name) > 100) throw new Error(`${name}: tar names over 100 bytes need a prefix field, which these archives don't use.`);
  const h = Buffer.alloc(BLOCK);
  field(h, 0, 100, name);
  octal(h, 100, 8, mode);
  octal(h, 108, 8, 0); // uid
  octal(h, 116, 8, 0); // gid
  octal(h, 124, 12, size);
  octal(h, 136, 12, 0); // mtime
  field(h, 148, 8, ' '.repeat(8)); // checksum, counted as spaces
  field(h, 156, 1, '0'); // a regular file
  field(h, 257, 6, 'ustar\0');
  field(h, 263, 2, '00');
  const sum = h.reduce((total, byte) => total + byte, 0);
  field(h, 148, 8, `${sum.toString(8).padStart(6, '0')}\0 `);
  return h;
}

export interface ArchiveFile {
  /** Path inside the archive, such as scripts/delete_local.py. */
  readonly name: string;
  readonly bytes: Uint8Array;
  readonly executable: boolean;
}

/** A tar of the files, in the order given, then two empty blocks. */
export function tar(files: readonly ArchiveFile[]): Buffer {
  const parts: Buffer[] = [];
  for (const file of files) {
    parts.push(header(file.name, file.bytes.length, file.executable ? 0o755 : 0o644));
    parts.push(Buffer.from(file.bytes));
    const pad = (BLOCK - (file.bytes.length % BLOCK)) % BLOCK;
    if (pad > 0) parts.push(Buffer.alloc(pad));
  }
  parts.push(Buffer.alloc(BLOCK * 2));
  return Buffer.concat(parts);
}

/**
 * Gzip with a fixed header: Node writes no file name and a zero time, and the operating-system
 * byte, which zlib sets from the platform it was built for, is set to Unix here.
 */
export function gzip(bytes: Buffer): Buffer {
  const out = gzipSync(bytes, { level: 9 });
  out[9] = 3;
  return out;
}

export function sha256(bytes: Uint8Array): string {
  return `sha256:${createHash('sha256').update(bytes).digest('hex')}`;
}

/** The files of a skill's folder, by their path inside it, with the executable bit as the checkout has it. */
export function skillFiles(repo: Repository, skill: Skill): ArchiveFile[] {
  const files = [...skill.files].sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  if (!files.some((file) => file.name === 'SKILL.md')) throw new Error(`skills/${skill.name} has no SKILL.md to put at the archive's root.`);
  return files.map((file) => ({
    name: file.name,
    bytes: readBytes(repo.root, file.path),
    executable: (statSync(path.join(repo.root, file.path)).mode & 0o111) !== 0,
  }));
}

export interface SkillArchive {
  readonly skill: Skill;
  /** The file name the archive is served as, next to the index. */
  readonly file: string;
  readonly bytes: Buffer;
  readonly digest: string;
}

let cached: { repo: Repository; archives: readonly SkillArchive[] } | undefined;

/** Every skill's archive, made once per build and shared, so read-only. */
export function skillArchives(repo: Repository): readonly SkillArchive[] {
  if (cached?.repo === repo) return cached.archives;
  const archives = repo.skills.map((skill) => {
    const bytes = gzip(tar(skillFiles(repo, skill)));
    return { skill, file: `${skill.name}.tar.gz`, bytes, digest: sha256(bytes) };
  });
  cached = { repo, archives };
  return archives;
}
