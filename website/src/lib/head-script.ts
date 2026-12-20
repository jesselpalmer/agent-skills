/**
 * The site's one inline script, in every page's <head>. It runs before the first paint, so the
 * page is laid out for the script from the start (the .js class) and example prompts already
 * show the agent's form a reader chose on an earlier visit (data-syn, see scripts/site.ts).
 *
 * The production Content-Security-Policy in vercel.json allows it by its SHA-256 hash, so any
 * change here must change that hash too; tests/unit/head-script.test.ts checks the two agree.
 */

/** Where the chosen form of example prompts is kept, in localStorage. */
export const SYNTAX_KEY = 'codepail-syntax';

/** The forms of example prompts other than the default /name. */
export const OTHER_SYNTAXES = ['dollar', 'name'] as const;

export const HEAD_SCRIPT =
  'document.documentElement.classList.add("js");' +
  `try{var s=localStorage.getItem("${SYNTAX_KEY}");` +
  `if(${OTHER_SYNTAXES.map((id) => `s==="${id}"`).join('||')})document.documentElement.setAttribute("data-syn",s)}catch(e){}`;
