import { SETTINGS_ID, STATCOUNTER_SCRIPT, type AnalyticsSettings, type StatcounterSettings } from '../lib/analytics.ts';

declare global {
  interface Window {
    sc_project?: number;
    sc_invisible?: number;
    sc_security?: string;
    sc_client_storage?: string;
  }
}

/**
 * Starts the visit counters the page names (components/Analytics.astro) once the page has loaded
 * and the browser has a quiet moment, so neither slows the page down.
 */
export function startAnalytics(): void {
  const element = document.getElementById(SETTINGS_ID);
  if (element === null) return;
  const settings = JSON.parse(element.textContent ?? '') as AnalyticsSettings;
  afterLoad(() => {
    if (settings.statcounter) startStatcounter(settings.statcounter);
    if (settings.posthog) {
      const posthog = settings.posthog;
      // Loaded only now, so the page never waits for it.
      import('./posthog.ts')
        .then(({ startPostHog }) => startPostHog(posthog))
        .catch((error: unknown) => console.warn('PostHog did not start:', error));
    }
  });
}

/** Runs once the page has loaded and the browser is idle, or 3 seconds after load at the latest. */
function afterLoad(run: () => void): void {
  const whenIdle = () => {
    if (typeof requestIdleCallback === 'function') requestIdleCallback(run, { timeout: 3000 });
    else setTimeout(run, 0);
  };
  if (document.readyState === 'complete') whenIdle();
  else addEventListener('load', whenIdle, { once: true });
}

/**
 * Statcounter's own snippet sets these settings in an inline script, which the
 * Content-Security-Policy doesn't allow, so they are set here before its counter loads.
 */
function startStatcounter({ project, security }: StatcounterSettings): void {
  window.sc_project = Number(project);
  window.sc_invisible = 1;
  window.sc_security = security;
  // Stops Statcounter's cookies.
  window.sc_client_storage = 'disabled';
  const script = document.createElement('script');
  script.src = STATCOUNTER_SCRIPT;
  script.async = true;
  document.head.append(script);
}
