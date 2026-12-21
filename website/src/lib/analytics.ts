/**
 * Statcounter and PostHog count the site's visits, with no consent banner (Jesse's choice). PostHog
 * keeps its visitor ID in a first-party cookie, as it does by default (since 2026-12-21: its
 * cookieless mode needs a project setting that would change Jesse's other sites). Statcounter runs
 * with its client storage disabled, which stops its cookies.
 *
 * Their tags are built only when their IDs are set as environment variables, and only Vercel's
 * Production environment sets them, so local builds, previews and tests count nothing:
 *
 *   PUBLIC_POSTHOG_PROJECT_TOKEN   the project token, phc_..., from PostHog's project settings
 *   PUBLIC_POSTHOG_HOST            https://us.i.posthog.com for PostHog's US cloud
 *   PUBLIC_STATCOUNTER_PROJECT     the Statcounter project number
 *   PUBLIC_STATCOUNTER_SECURITY    the project's security code, the sc_security value in its code
 *
 * A half-set or malformed pair stops the build, and so does a Content-Security-Policy that would
 * block what the tags load, rather than the site going live counting nothing.
 *
 * Nothing here may import Node modules: the page's script imports these types and constants.
 */

export interface PostHogSettings {
  readonly token: string;
  /** An https origin, such as https://us.i.posthog.com. */
  readonly host: string;
}

export interface StatcounterSettings {
  /** Digits only. */
  readonly project: string;
  /** Eight lowercase hex digits. */
  readonly security: string;
}

export interface AnalyticsSettings {
  readonly posthog: PostHogSettings | null;
  readonly statcounter: StatcounterSettings | null;
}

export const ANALYTICS_VARIABLES = [
  'PUBLIC_POSTHOG_PROJECT_TOKEN',
  'PUBLIC_POSTHOG_HOST',
  'PUBLIC_STATCOUNTER_PROJECT',
  'PUBLIC_STATCOUNTER_SECURITY',
] as const;

export type AnalyticsEnv = Readonly<Partial<Record<(typeof ANALYTICS_VARIABLES)[number], string | undefined>>>;

/** Statcounter's counter, which its own snippet loads. */
export const STATCOUNTER_SCRIPT = 'https://www.statcounter.com/counter/counter.js';
/** Where the counter sends its hits, as beacons, requests and images. */
const STATCOUNTER_HITS = 'https://c.statcounter.com';

/** The id of the element that carries the settings to the page's script. */
export const SETTINGS_ID = 'analytics-settings';

function pairOf(env: AnalyticsEnv, first: keyof AnalyticsEnv, second: keyof AnalyticsEnv): [string, string] | null {
  const a = env[first]?.trim() ?? '';
  const b = env[second]?.trim() ?? '';
  if (a === '' && b === '') return null;
  if (a === '' || b === '') {
    const [set, unset] = a === '' ? [second, first] : [first, second];
    throw new Error(`${set} is set but ${unset} is not. Set both, or neither to leave the counter out.`);
  }
  return [a, b];
}

function postHogFrom(token: string, host: string): PostHogSettings {
  if (!/^phc_[A-Za-z0-9]+$/.test(token)) {
    throw new Error('PUBLIC_POSTHOG_PROJECT_TOKEN should be the project token from PostHog, phc_ followed by letters and digits.');
  }
  let url: URL | null = null;
  try {
    url = new URL(host);
  } catch {
    // Reported below.
  }
  if (url === null || url.protocol !== 'https:' || host.replace(/\/$/, '') !== url.origin) {
    throw new Error('PUBLIC_POSTHOG_HOST should be an https address with no path, such as https://us.i.posthog.com.');
  }
  return { token, host: url.origin };
}

function statcounterFrom(project: string, security: string): StatcounterSettings {
  if (!/^\d+$/.test(project)) {
    throw new Error('PUBLIC_STATCOUNTER_PROJECT should be the Statcounter project number, digits only.');
  }
  if (!/^[0-9a-f]{8}$/i.test(security)) {
    throw new Error('PUBLIC_STATCOUNTER_SECURITY should be the security code from the Statcounter code: 8 letters and digits, 0-9 and a-f.');
  }
  return { project, security: security.toLowerCase() };
}

/** Which counters to build, from the environment. Throws when a pair is half-set or malformed. */
export function analyticsFrom(env: AnalyticsEnv): AnalyticsSettings {
  const posthog = pairOf(env, 'PUBLIC_POSTHOG_PROJECT_TOKEN', 'PUBLIC_POSTHOG_HOST');
  const statcounter = pairOf(env, 'PUBLIC_STATCOUNTER_PROJECT', 'PUBLIC_STATCOUNTER_SECURITY');
  return {
    posthog: posthog && postHogFrom(...posthog),
    statcounter: statcounter && statcounterFrom(...statcounter),
  };
}

/** The counters' names, for the line that tells visitors about them. */
export function counterNames(settings: AnalyticsSettings): string[] {
  return [settings.statcounter && 'Statcounter', settings.posthog && 'PostHog'].filter((name) => name !== null);
}

/**
 * The hosts PostHog's script talks to. Its cloud sends events to the region's host, such as
 * us.i.posthog.com, and serves the project's settings from that region's assets host. The script
 * itself is bundled with the site, so no PostHog host serves scripts.
 */
export function postHogOrigins(host: string): string[] {
  const cloud = /^https:\/\/(us|eu)\.i\.posthog\.com$/.exec(host);
  return cloud ? [host, `https://${cloud[1]}-assets.i.posthog.com`] : [host];
}

export type PolicyDirective = 'script-src' | 'connect-src' | 'img-src';

/** What the Content-Security-Policy has to allow for the counters to work. */
export function sourcesNeeded(settings: AnalyticsSettings): Record<PolicyDirective, string[]> {
  const needed: Record<PolicyDirective, string[]> = { 'script-src': [], 'connect-src': [], 'img-src': [] };
  if (settings.posthog) needed['connect-src'].push(...postHogOrigins(settings.posthog.host));
  if (settings.statcounter) {
    needed['script-src'].push(new URL(STATCOUNTER_SCRIPT).origin);
    needed['connect-src'].push(STATCOUNTER_HITS);
    // The counter's fallback hit, and the image that counts visitors without JavaScript.
    needed['img-src'].push(STATCOUNTER_HITS);
  }
  return needed;
}

/** Sources the counters need that the policy doesn't allow, as "directive source". */
export function blockedByPolicy(settings: AnalyticsSettings, policy: string): string[] {
  const directives = new Map<string, string[]>();
  for (const part of policy.split(';')) {
    const [name, ...values] = part.trim().split(/\s+/);
    if (name) directives.set(name.toLowerCase(), values);
  }
  const blocked: string[] = [];
  for (const [directive, sources] of Object.entries(sourcesNeeded(settings))) {
    const allowed = directives.get(directive) ?? directives.get('default-src') ?? [];
    for (const source of sources) {
      if (!allowed.includes(source)) blocked.push(`${directive} ${source}`);
    }
  }
  return blocked;
}

/** The image Statcounter counts visitors by when JavaScript is off. */
export function statcounterPixel({ project, security }: StatcounterSettings): string {
  return `${STATCOUNTER_HITS}/${project}/0/${security}/1/`;
}
