import path from 'node:path';
import { fileURLToPath } from 'node:url';
import sitemap from '@astrojs/sitemap';
import { defineConfig } from 'astro/config';
import type { AstroIntegration } from 'astro';
import type { Plugin } from 'vite';
import { writeMarkdownCopies } from './src/lib/agents/copies.ts';
import { pagesWithPlaceholders, refusesPlaceholders } from './src/lib/release.ts';
import { markRepositoryChanged } from './src/lib/repo/version.ts';
import { REPOSITORY_INPUTS } from './src/lib/repo/inputs.ts';
import { site } from './src/site.ts';

/**
 * The site is generated from files it reads rather than imports: the repository's files listed in
 * src/lib/repo/inputs.ts, outside this folder, and the data in src/data/. When any of them change,
 * the pages load them again (src/lib/repo/version.ts) and the browser reloads.
 */
function watchRepository(): Plugin {
  const repo = path.resolve('..');
  const watched = [...REPOSITORY_INPUTS.map((entry) => path.join(repo, entry)), path.resolve('src', 'data')];
  return {
    name: 'codepail:watch-repository',
    configureServer(server) {
      server.watcher.add(watched);
      const reload = (file: string) => {
        if (watched.some((entry) => file === entry || file.startsWith(`${entry}${path.sep}`))) {
          markRepositoryChanged();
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

/**
 * Vercel's production builds and CI stop while a page still shows a placeholder only the
 * maintainer can fill (src/lib/release.ts). Vercel previews and local builds keep them, marked, so
 * they can be reviewed.
 */
function releaseCheck(): AstroIntegration {
  return {
    name: 'codepail:release-check',
    hooks: {
      'astro:build:done': ({ dir }) => {
        if (!refusesPlaceholders(process.env)) return;
        const pages = pagesWithPlaceholders(fileURLToPath(dir));
        if (pages.length > 0) {
          throw new Error(`These pages still show placeholders, which can't go to production: ${pages.join(', ')}. Fill them in first.`);
        }
      },
    },
  };
}

/**
 * For agents: once the pages are built, each one that announces a Markdown copy in its head gets
 * one beside it, made from the built page, and llms-full.txt collects the copies llms.txt lists
 * (src/lib/agents/copies.ts). The dev server doesn't make them; build and serve to see them.
 */
function markdownCopies(): AstroIntegration {
  return {
    name: 'codepail:markdown-copies',
    hooks: {
      'astro:build:done': ({ dir, logger }) => {
        const { pages, fullText } = writeMarkdownCopies(fileURLToPath(dir), new URL(site.url));
        if (!fullText) throw new Error('The build has no llms.txt, so llms-full.txt could not be made.');
        logger.info(`Wrote the Markdown copy of ${pages} pages, and llms-full.txt.`);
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
  integrations: [sitemap(), repositoryIntegration(), releaseCheck(), markdownCopies()],
  devToolbar: { enabled: false },
  // 0 keeps Vite from inlining small scripts and files, which script-src 'self' would block.
  vite: {
    build: { assetsInlineLimit: 0 },
    // The layout loads brand/tokens.css and the logo from the repository root.
    server: { fs: { allow: [path.resolve('..')] } },
  },
});
