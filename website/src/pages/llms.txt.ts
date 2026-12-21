import type { APIRoute } from 'astro';
import { llmsTxt } from '../lib/agents/llms.ts';
import { getDemos } from '../lib/demos.ts';
import { getRepository } from '../lib/repo/index.ts';

export const GET: APIRoute = () =>
  new Response(llmsTxt(getRepository(), getDemos()), {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
