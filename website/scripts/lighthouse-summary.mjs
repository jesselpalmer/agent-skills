#!/usr/bin/env node
/**
 * Prints the scores from the last `npm run lighthouse` as a Markdown table, and adds the table to
 * the GitHub Actions job summary when GITHUB_STEP_SUMMARY is set, so a failure can be read without
 * downloading the reports. The full reports stay in .lighthouseci/.
 *
 * Run with: npm run lighthouse:summary
 */
import { appendFileSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const manifestPath = fileURLToPath(new URL('../.lighthouseci/manifest.json', import.meta.url));
const categories = [
  ['performance', 'Performance'],
  ['accessibility', 'Accessibility'],
  ['best-practices', 'Best practices'],
  ['seo', 'SEO'],
];
const timings = [
  ['first-contentful-paint', 'FCP'],
  ['largest-contentful-paint', 'LCP'],
  ['total-blocking-time', 'TBT'],
  ['cumulative-layout-shift', 'CLS'],
];

let manifest;
try {
  manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
} catch (error) {
  console.error(`Can't read ${manifestPath}: ${error.message}\nRun npm run lighthouse first.`);
  process.exit(1);
}

/** Runs grouped by page, in the order Lighthouse ran them. */
const pages = new Map();
for (const run of manifest) {
  const path = new URL(run.url).pathname;
  pages.set(path, [...(pages.get(path) ?? []), run]);
}

const score = (value) => (typeof value === 'number' ? String(Math.round(value * 100)) : 'error');

const rows = [...pages].map(([path, runs]) => {
  const scores = categories.map(([key]) => {
    const values = runs.map((run) => score(run.summary[key]));
    return new Set(values).size === 1 ? values[0] : values.join(', ');
  });
  const median = runs.find((run) => run.isRepresentativeRun);
  const audits = median ? JSON.parse(readFileSync(median.jsonPath, 'utf8')).audits : {};
  const times = timings.map(([key]) => audits[key]?.displayValue ?? 'n/a');
  return `| \`${path}\` | ${[...scores, ...times].join(' | ')} |`;
});

const runCounts = new Set([...pages.values()].map((runs) => runs.length));
const header = [...categories, ...timings].map(([, label]) => label);
const table = [
  '## Lighthouse',
  '',
  `${[...runCounts].join(' or ')} run(s) per page, scores in run order. ` +
    '`npm run lighthouse` checks the median score of each page against lighthouserc.cjs. ' +
    'Timings are from the median run.',
  '',
  `| Page | ${header.join(' | ')} |`,
  `| --- | ${header.map(() => '---').join(' | ')} |`,
  ...rows,
  '',
].join('\n');

console.log(table);
if (process.env['GITHUB_STEP_SUMMARY']) {
  appendFileSync(process.env['GITHUB_STEP_SUMMARY'], `${table}\n`);
}
