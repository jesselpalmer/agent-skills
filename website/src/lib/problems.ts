/**
 * What happens when the site and the files it is built from disagree. Builds and tests stop, so a
 * changed skill can't ship with stale claims; CODEPAIL_ALLOW_STALE=1 builds anyway and only warns.
 * The dev server warns too, so a half-finished edit doesn't take the preview down. astro.config.ts
 * sets CODEPAIL_DEV_SERVER for `astro dev` only, whatever NODE_ENV says.
 */
export function devServer(): boolean {
  return process.env['CODEPAIL_DEV_SERVER'] === '1';
}

export function reportProblems(summary: string, problems: readonly string[]): void {
  if (problems.length === 0) return;
  const message = `${summary}:\n${problems.map((problem) => `  - ${problem}`).join('\n')}`;
  if (devServer() || process.env['CODEPAIL_ALLOW_STALE'] === '1') console.warn(message);
  else throw new Error(message);
}
