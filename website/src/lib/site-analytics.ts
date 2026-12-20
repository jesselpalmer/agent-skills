import vercel from '../../vercel.json';
import { site } from '../site.ts';
import { analyticsFrom, blockedByPolicy, type AnalyticsSettings } from './analytics.ts';

interface VercelHeaderRule {
  readonly source: string;
  readonly has?: readonly { readonly type: string; readonly value: string }[];
  readonly headers: readonly { readonly key: string; readonly value: string }[];
}

/**
 * The Content-Security-Policy headers vercel.json sends with pages on a host. A browser applies
 * every one it gets, so a source has to be allowed by each.
 */
export function policiesFor(config: { readonly headers?: readonly VercelHeaderRule[] }, host: string): string[] {
  return (config.headers ?? [])
    .filter((rule) => rule.source === '/(.*)' && (rule.has ?? []).every((condition) => condition.type === 'host' && condition.value === host))
    .flatMap((rule) => rule.headers)
    .filter((header) => header.key.toLowerCase() === 'content-security-policy')
    .map((header) => header.value);
}

/** Throws when the counters are configured but a policy on the host would block them. */
export function checkPolicies(settings: AnalyticsSettings, policies: readonly string[], host: string): void {
  if (settings.posthog === null && settings.statcounter === null) return;
  if (policies.length === 0) {
    throw new Error(`vercel.json sends no Content-Security-Policy on ${host}, which the site expects. Restore it before turning on the visit counters.`);
  }
  const blocked = [...new Set(policies.flatMap((policy) => blockedByPolicy(settings, policy)))];
  if (blocked.length > 0) {
    throw new Error(
      `The Content-Security-Policy in vercel.json would block the visit counters on ${host}. Add these sources to it: ${blocked.join('; ')}.`,
    );
  }
}

function siteAnalytics(): AnalyticsSettings {
  // Read one by one, so Vite fills in each value when it builds.
  const settings = analyticsFrom({
    PUBLIC_POSTHOG_PROJECT_TOKEN: import.meta.env.PUBLIC_POSTHOG_PROJECT_TOKEN,
    PUBLIC_POSTHOG_HOST: import.meta.env.PUBLIC_POSTHOG_HOST,
    PUBLIC_STATCOUNTER_PROJECT: import.meta.env.PUBLIC_STATCOUNTER_PROJECT,
    PUBLIC_STATCOUNTER_SECURITY: import.meta.env.PUBLIC_STATCOUNTER_SECURITY,
  });
  const host = new URL(site.url).host;
  checkPolicies(settings, policiesFor(vercel, host), host);
  return settings;
}

/** The visit counters this build includes (see analytics.ts). */
export const analytics = siteAnalytics();
