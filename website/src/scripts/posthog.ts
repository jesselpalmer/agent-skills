import { AnalyticsExtensions } from 'posthog-js/dist/extension-bundles';
import { posthog } from 'posthog-js/dist/module.slim.no-external';
// The extensions' own code, which PostHog's other builds fetch from its servers when they start.
import 'posthog-js/dist/dead-clicks-autocapture';
import 'posthog-js/dist/web-vitals';
import type { PostHogSettings } from '../lib/analytics.ts';

/**
 * PostHog's slim build with its web analytics parts: page views and leaves, clicks, heatmaps, dead
 * clicks and web vitals. Everything is bundled with the site, because the Content-Security-Policy
 * doesn't allow scripts from PostHog's servers. It keeps its visitor ID in a first-party cookie, as
 * PostHog normally does, with no consent banner (Jesse's choice, 2026-12-21: a small, low-traffic site).
 */
export function startPostHog({ token, host }: PostHogSettings): void {
  posthog.init(token, {
    api_host: host,
    defaults: '2026-08-30',
    person_profiles: 'never',
    disable_external_dependency_loading: true,
    extensionClasses: AnalyticsExtensions,
  });
}
