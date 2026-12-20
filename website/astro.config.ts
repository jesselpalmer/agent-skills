import path from 'node:path';
import sitemap from '@astrojs/sitemap';
import { defineConfig } from 'astro/config';
import type { AstroIntegration } from 'astro';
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

/**
 * The dev server marks itself (see src/lib/problems.ts), so a mismatch between the site and the
 * repository only warns while editing, and reloads pages when the repository changes. Builds,
 * whatever NODE_ENV says, never set the mark.
 */
function repositoryIntegration(): AstroIntegration {
  return {
    name: 'codepail:repository',
    hooks: {
      'astro:config:setup': ({ command, updateConfig }) => {
        if (command !== 'dev') return;
        process.env['CODEPAIL_DEV_SERVER'] = '1';
        updateConfig({ vite: { plugins: [watchRepository()] } });
      },
    },
  };
}

export default defineConfig({
  site: site.url,
  // Pages are built as skills/ci.html and live at /skills/ci rather than /skills/ci/; vercel.json
  // serves them with cleanUrls.
  trailingSlash: 'never',
  // The production Content-Security-Policy in vercel.json allows only scripts and stylesheets
  // served from the site itself, so no stylesheet is inlined into the page.
  build: { format: 'file', inlineStylesheets: 'never' },
  // Astro 7 applies JSX whitespace rules by default, which drops the space between a line of prose
  // and a link that starts the next line. Lossless compression keeps prose as written.
  compressHTML: true,
  integrations: [sitemap(), repositoryIntegration()],
  devToolbar: { enabled: false },
  // 0 keeps Vite from inlining small scripts and files, which script-src 'self' would block.
  vite: {
    build: { assetsInlineLimit: 0 },
    // The layout loads brand/tokens.css and the logo from the repository root.
    server: { fs: { allow: [path.resolve('..')] } },
  },
});
