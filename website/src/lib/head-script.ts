/**
 * The site's one inline script, in every page's <head>. It runs before the first paint, so the
 * page is laid out for the script from the start (the .js class) and example prompts already
 * show the agent's form a reader chose on an earlier visit (data-syn, see scripts/site.ts).
 *
 * If the site's script never runs (it failed to load, or the policy refused it), the .js class
 * would hide what only the script can show, such as the runs after the first and the menu behind
 * its button. So once the page is parsed, by which time the deferred module has run or failed,
 * the class is taken off again unless scripts/site.ts marked the page data-enhanced.
 *
 * The production Content-Security-Policy in vercel.json allows it by its SHA-256 hash, so any
 * change here must change that hash too; tests/unit/head-script.test.ts checks the two agree.
 */

/** Where the chosen form of example prompts is kept, in localStorage. */
export const SYNTAX_KEY = 'codepail-syntax';

/** The forms an example prompt can take, the default /name first: $name for Codex, or the skill asked for by name. */
export const SYNTAXES = ['slash', 'dollar', 'name'] as const;
export type Syntax = (typeof SYNTAXES)[number];

/** The forms other than the default, which the head script restores from an earlier visit. */
export const OTHER_SYNTAXES = SYNTAXES.filter((id): id is Exclude<Syntax, 'slash'> => id !== 'slash');

/** The attribute scripts/site.ts sets on <html> once it has enhanced the page. */
export const ENHANCED = 'data-enhanced';

// In a function, so it adds no globals.
export const HEAD_SCRIPT =
  '(function(){var h=document.documentElement;h.classList.add("js");' +
  `document.addEventListener("DOMContentLoaded",function(){if(!h.hasAttribute("${ENHANCED}"))h.classList.remove("js")});` +
  `try{var s=localStorage.getItem("${SYNTAX_KEY}");` +
  `if(${OTHER_SYNTAXES.map((id) => `s==="${id}"`).join('||')})h.setAttribute("data-syn",s)}catch(e){}})()`;
