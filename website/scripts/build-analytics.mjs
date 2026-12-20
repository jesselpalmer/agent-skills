#!/usr/bin/env node
/**
 * Builds the site into dist-analytics/ with made-up Statcounter and PostHog IDs, the way Vercel's
 * Production environment builds it with real ones (src/lib/analytics.ts). The browser tests use it
 * to check the visit counters and Lighthouse to measure them. The IDs belong to no real project,
 * and neither the tests nor Lighthouse let a request reach those services.
 *
 * Usage: node scripts/build-analytics.mjs
 */
import { build } from 'astro';

Object.assign(process.env, {
  PUBLIC_POSTHOG_PROJECT_TOKEN: 'phc_codepailtestbuild',
  PUBLIC_POSTHOG_HOST: 'https://us.i.posthog.com',
  PUBLIC_STATCOUNTER_PROJECT: '0',
  PUBLIC_STATCOUNTER_SECURITY: '00000000',
});

await build({ outDir: './dist-analytics' });
