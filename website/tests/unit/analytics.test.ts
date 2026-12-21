import { readFileSync } from 'node:fs';
import { describe, expect, test } from 'vitest';
import {
  analyticsFrom,
  blockedByPolicy,
  counterNames,
  postHogOrigins,
  sourcesNeeded,
  statcounterPixel,
  type AnalyticsEnv,
} from '../../src/lib/analytics.ts';
import { analytics, checkPolicies, policiesFor } from '../../src/lib/site-analytics.ts';

const posthog = { PUBLIC_POSTHOG_PROJECT_TOKEN: 'phc_AbC123', PUBLIC_POSTHOG_HOST: 'https://us.i.posthog.com' };
const statcounter = { PUBLIC_STATCOUNTER_PROJECT: '12345678', PUBLIC_STATCOUNTER_SECURITY: 'A1B2C3D4' };
const vercel = JSON.parse(readFileSync('vercel.json', 'utf8')) as Parameters<typeof policiesFor>[0];

describe('which counters a build includes', () => {
  test('none unless their IDs are set, as in local builds, previews and these tests', () => {
    expect(analyticsFrom({})).toEqual({ posthog: null, statcounter: null });
    expect(analyticsFrom({ PUBLIC_POSTHOG_HOST: ' ', PUBLIC_STATCOUNTER_PROJECT: '' })).toEqual({ posthog: null, statcounter: null });
    expect(analytics).toEqual({ posthog: null, statcounter: null });
  });

  test('each counter whose pair of IDs is set', () => {
    expect(analyticsFrom({ ...posthog, ...statcounter })).toEqual({
      posthog: { token: 'phc_AbC123', host: 'https://us.i.posthog.com' },
      statcounter: { project: '12345678', security: 'a1b2c3d4' },
    });
    expect(analyticsFrom({ ...statcounter }).posthog).toBeNull();
    expect(analyticsFrom({ ...posthog, PUBLIC_POSTHOG_HOST: 'https://eu.i.posthog.com/' }).posthog?.host).toBe('https://eu.i.posthog.com');
  });

  test.each<[string, AnalyticsEnv, RegExp]>([
    ['a token without its host', { PUBLIC_POSTHOG_PROJECT_TOKEN: 'phc_AbC123' }, /PUBLIC_POSTHOG_PROJECT_TOKEN is set but PUBLIC_POSTHOG_HOST is not/],
    ['a host without its token', { PUBLIC_POSTHOG_HOST: 'https://us.i.posthog.com' }, /PUBLIC_POSTHOG_HOST is set but PUBLIC_POSTHOG_PROJECT_TOKEN is not/],
    ['a personal API key in place of the project token', { ...posthog, PUBLIC_POSTHOG_PROJECT_TOKEN: 'phx_secret' }, /project token/],
    ['a host over plain http', { ...posthog, PUBLIC_POSTHOG_HOST: 'http://us.i.posthog.com' }, /https address/],
    ['a host with a path', { ...posthog, PUBLIC_POSTHOG_HOST: 'https://us.i.posthog.com/ingest' }, /no path/],
    ['a host that is not a URL', { ...posthog, PUBLIC_POSTHOG_HOST: 'us.i.posthog.com' }, /https address/],
    ['a Statcounter project without its code', { PUBLIC_STATCOUNTER_PROJECT: '12345678' }, /PUBLIC_STATCOUNTER_SECURITY is not/],
    ['a project that is not a number', { ...statcounter, PUBLIC_STATCOUNTER_PROJECT: 'codepail' }, /digits only/],
    ['a security code of the wrong length', { ...statcounter, PUBLIC_STATCOUNTER_SECURITY: 'a1b2c3' }, /8 letters and digits/],
  ])('stop the build for %s', (_, env, message) => {
    expect(() => analyticsFrom(env)).toThrow(message);
  });

  test('name the counters for the note in the footer, Statcounter first', () => {
    expect(counterNames(analyticsFrom({ ...posthog, ...statcounter }))).toEqual(['Statcounter', 'PostHog']);
    expect(counterNames(analyticsFrom({ ...posthog }))).toEqual(['PostHog']);
    expect(counterNames(analyticsFrom({}))).toEqual([]);
  });

  test("point Statcounter's no-JavaScript image at the project", () => {
    const settings = analyticsFrom({ ...statcounter }).statcounter;
    expect(settings && statcounterPixel(settings)).toBe('https://c.statcounter.com/12345678/0/a1b2c3d4/1/');
  });
});

describe('the Content-Security-Policy the counters need', () => {
  test("PostHog's cloud sends events to its region's host and settings from the region's assets host", () => {
    expect(postHogOrigins('https://us.i.posthog.com')).toEqual(['https://us.i.posthog.com', 'https://us-assets.i.posthog.com']);
    expect(postHogOrigins('https://eu.i.posthog.com')).toEqual(['https://eu.i.posthog.com', 'https://eu-assets.i.posthog.com']);
    expect(postHogOrigins('https://ph.example.com')).toEqual(['https://ph.example.com']);
  });

  test('Statcounter loads its counter from www and sends hits to c', () => {
    expect(sourcesNeeded(analyticsFrom({ ...statcounter }))).toEqual({
      'script-src': ['https://www.statcounter.com'],
      'connect-src': ['https://c.statcounter.com'],
      'img-src': ['https://c.statcounter.com'],
    });
  });

  test('no PostHog host may serve scripts, since its code is bundled with the site', () => {
    expect(sourcesNeeded(analyticsFrom({ ...posthog }))['script-src']).toEqual([]);
  });

  test('a source missing from a directive is reported, and default-src stands in for a missing directive', () => {
    const settings = analyticsFrom({ ...posthog, ...statcounter });
    expect(blockedByPolicy(settings, "default-src 'self'")).toEqual([
      'script-src https://www.statcounter.com',
      'connect-src https://us.i.posthog.com',
      'connect-src https://us-assets.i.posthog.com',
      'connect-src https://c.statcounter.com',
      'img-src https://c.statcounter.com',
    ]);
    expect(blockedByPolicy(settings, "default-src 'self' https://www.statcounter.com https://us.i.posthog.com https://us-assets.i.posthog.com https://c.statcounter.com")).toEqual([]);
  });

  test("vercel.json's production policy allows the US cloud and Statcounter, and no more than they need", () => {
    const policies = policiesFor(vercel, 'codepail.dev');
    expect(policies).toHaveLength(1);
    const settings = analyticsFrom({ ...posthog, ...statcounter });
    expect(() => checkPolicies(settings, policies, 'codepail.dev')).not.toThrow();
    // Every other site the policy names, directive by directive.
    const named = Object.fromEntries(
      (policies[0] ?? '').split(';').map((part) => {
        const [name = '', ...sources] = part.trim().split(/\s+/);
        return [name, sources.filter((source) => source.startsWith('https:'))];
      }),
    );
    for (const [directive, sources] of Object.entries(sourcesNeeded(settings))) expect(named[directive], directive).toEqual(sources);
    expect(Object.values(named).flat()).toHaveLength(Object.values(sourcesNeeded(settings)).flat().length);
  });

  test('stop the build when the policy would block a counter', () => {
    const eu = analyticsFrom({ ...posthog, PUBLIC_POSTHOG_HOST: 'https://eu.i.posthog.com' });
    expect(() => checkPolicies(eu, policiesFor(vercel, 'codepail.dev'), 'codepail.dev')).toThrow(
      /Add these sources to it: connect-src https:\/\/eu\.i\.posthog\.com; connect-src https:\/\/eu-assets\.i\.posthog\.com\./,
    );
    expect(() => checkPolicies(eu, [], 'codepail.dev')).toThrow(/sends no Content-Security-Policy on codepail.dev/);
    expect(() => checkPolicies(analyticsFrom({}), [], 'codepail.dev')).not.toThrow();
  });

  test('previews, on other hosts, get no policy, so nothing there is checked or blocked', () => {
    expect(policiesFor(vercel, 'codepail-git-branch.vercel.app')).toEqual([]);
  });
});
