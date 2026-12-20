import path from 'node:path';
import sitemap from '@astrojs/sitemap';
import { defineConfig } from 'astro/config';
import type { Plugin } from 'vite';
import { site } from './src/site.ts';

/**
 * The site is generated from files outside this folder (skills/, README.md, install.py, tests/).
 * Reload the dev server's pages when any of them change.
 */
function watchRepository(): Plugin {
  const repo = path.resolve('..');
  const watched = ['skills', 'README.md', 'install.py', 'tests'].map((entry) => path.join(repo, entry));
  return {
    name: 'codepail:watch-repository',
    configureServer(server) {
      server.watcher.add(watched);
      const reload = (file: string) => {
        if (watched.some((entry) => file === entry || file.startsWith(`${entry}${path.sep}`))) {
          server.ws.send({ type: 'full-reload' });
        }
      };
      server.watcher.on('change', reload);
      server.watcher.on('add', reload);
      server.watcher.on('unlink', reload);
    },
  };
}

export default defineConfig({
  site: site.url,
  // Pages live at /skills/ci rather than /skills/ci/. vercel.json serves them with cleanUrls.
  trailingSlash: 'never',
  // The production Content-Security-Policy in vercel.json allows only scripts and stylesheets
  // served from the site itself, so nothing is inlined into the page.
  build: { format: 'file', inlineStylesheets: 'never' },
  // Astro 7 applies JSX whitespace rules by default, which drops the space between a line of prose
  // and a link that starts the next line. Lossless compression keeps prose as written.
  compressHTML: true,
  integrations: [sitemap()],
  devToolbar: { enabled: false },
  vite: { plugins: [watchRepository()], build: { assetsInlineLimit: 0 } },
});
