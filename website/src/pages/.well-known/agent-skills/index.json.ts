import type { APIRoute } from 'astro';
import { discoveryIndex } from '../../../lib/agents/discovery.ts';
import { getRepository } from '../../../lib/repo/index.ts';

/** The Agent Skills discovery index: every skill, with its archive and digest (lib/agents/discovery.ts). */
export const GET: APIRoute = () =>
  new Response(`${JSON.stringify(discoveryIndex(getRepository()), null, 2)}\n`, {
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
  });
