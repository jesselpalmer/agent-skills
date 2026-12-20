/** The environment variables the site reads. See src/lib/analytics.ts. */
interface ImportMetaEnv {
  readonly PUBLIC_POSTHOG_PROJECT_TOKEN?: string;
  readonly PUBLIC_POSTHOG_HOST?: string;
  readonly PUBLIC_STATCOUNTER_PROJECT?: string;
  readonly PUBLIC_STATCOUNTER_SECURITY?: string;
}
