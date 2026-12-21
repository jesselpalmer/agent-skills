import type { APIRoute, GetStaticPaths, InferGetStaticPropsType } from 'astro';
import { skillArchives } from '../../../lib/agents/archive.ts';
import { getRepository } from '../../../lib/repo/index.ts';

type Props = InferGetStaticPropsType<typeof getStaticPaths>;

/** Each skill's folder as a reproducible .tar.gz, the bytes the discovery index's digest is of. */
export const getStaticPaths = (() => skillArchives(getRepository()).map((archive) => ({ params: { name: archive.skill.name }, props: { archive } }))) satisfies GetStaticPaths;

export const GET: APIRoute<Props> = ({ props }) => new Response(new Uint8Array(props.archive.bytes), { headers: { 'Content-Type': 'application/gzip' } });
