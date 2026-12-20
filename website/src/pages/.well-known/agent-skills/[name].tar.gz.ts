import type { APIRoute, GetStaticPaths } from 'astro';
import { skillArchives } from '../../../lib/agents/archive.ts';
import { getRepository } from '../../../lib/repo/index.ts';

/** Each skill's folder as a reproducible .tar.gz, the bytes the discovery index's digest is of. */
export const getStaticPaths = (() => skillArchives(getRepository()).map((archive) => ({ params: { name: archive.skill.name } }))) satisfies GetStaticPaths;

export const GET: APIRoute = ({ params }) => {
  const archive = skillArchives(getRepository()).find((a) => a.skill.name === params['name']);
  if (archive === undefined) throw new Error(`No skill named ${String(params['name'])} to archive.`);
  return new Response(new Uint8Array(archive.bytes), { headers: { 'Content-Type': 'application/gzip' } });
};
