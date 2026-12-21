/**
 * The site's enhancements. Every page is complete without them: this adds Copy buttons, tabs for
 * the recorded runs, the small-screen menu, one remembered agent choice for example prompts,
 * opening a row a link points to, and polite announcements of what changed. No keyboard shortcuts,
 * and no timers that move content.
 *
 * A control that needs this script is in the page from the first paint but unseen until it is
 * wired up here (data-ready, see site.css), so nothing moves when the script arrives and no button
 * does nothing if it never does. If this script never runs, or fails part way, the page goes back
 * to its layout without scripts (see lib/head-script.ts and fallBack below).
 */
import { DEFAULT_SYNTAX, ENHANCED, SYNTAX_KEY, SYNTAXES, type Syntax } from '../lib/head-script.ts';

const doc = document;
const root = doc.documentElement;

/**
 * Every listener this script adds is added with this signal. If a step fails, fallBack aborts it,
 * which takes them all off again, so a page back in its layout without scripts runs none of this.
 */
const enhancing = new AbortController();
const { signal } = enhancing;

function all<T extends Element = HTMLElement>(selector: string, from: ParentNode = doc): T[] {
  return [...from.querySelectorAll<T>(selector)];
}

function ready(element: Element) {
  element.setAttribute('data-ready', '');
}

/** Say something to screen readers, through the page's polite live region. */
function say(text: string) {
  const live = doc.getElementById('site-live');
  if (live === null) return;
  // Emptied first, so the same message said twice is read twice.
  live.textContent = '';
  window.setTimeout(() => {
    live.textContent = text;
  }, 40);
}

/* ---- copy ---- */

const COPY_RESET_MS = 1600;
const apple = /Mac|iPhone|iPad/.test(navigator.platform);

/** The text of an element as it shows: for a prompt, the one form of it the reader's choice shows. */
function visibleText(element: Element): string {
  // A form that is not chosen is either not displayed or, where it keeps its room, not visible.
  const shown = all('.syn', element).find((form) => {
    const style = getComputedStyle(form);
    return style.display !== 'none' && style.visibility !== 'hidden';
  });
  return (shown ?? element).textContent?.trim() ?? '';
}

async function writeText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (error) {
    // Insecure pages have no navigator.clipboard, and browsers can refuse the write.
    console.debug('Clipboard write failed; selecting the text instead.', error);
    return false;
  }
}

/** Select the text a button copies, so it can be copied by hand. The "$ " prompts can't be selected (site.css). */
function selectSource(button: HTMLElement): boolean {
  const from = button.dataset['copyFrom'];
  const source = from !== undefined ? doc.getElementById(from) : button.closest('.block, .prompt-line, .proc-step')?.querySelector('pre, .prompt');
  const selection = window.getSelection();
  if (source === null || source === undefined || selection === null) return false;
  const shown = all('.syn', source).find((form) => getComputedStyle(form).display !== 'none') ?? source;
  const range = doc.createRange();
  range.selectNodeContents(shown);
  selection.removeAllRanges();
  selection.addRange(range);
  return true;
}

function enableCopy() {
  for (const button of all<HTMLButtonElement>('button.copy')) {
    let reset: number | undefined;
    const from = button.dataset['copyFrom'];
    // It could only ever say "Not copied", so the page goes back to its layout without scripts.
    if (from !== undefined && doc.getElementById(from) === null) throw new Error(`A Copy button copies from #${from}, which is not on the page.`);
    button.addEventListener('click', async () => {
      const source = from !== undefined ? doc.getElementById(from) : null;
      const text = button.dataset['copy'] ?? (source !== null ? visibleText(source) : '');
      const copied = text !== '' && (await writeText(text));
      const keys = apple ? '⌘C' : 'Ctrl+C';
      window.clearTimeout(reset);
      if (copied) {
        button.textContent = 'Copied';
        button.classList.add('done');
        say('Copied to the clipboard.');
      } else if (selectSource(button)) {
        button.textContent = `Press ${keys}`;
        say(`Could not copy. The text is selected; press ${keys} to copy it.`);
      } else {
        button.textContent = 'Not copied';
        say('Could not copy. Select the text instead.');
      }
      reset = window.setTimeout(() => {
        button.textContent = 'Copy';
        button.classList.remove('done');
      }, COPY_RESET_MS);
    }, { signal });
    ready(button);
  }
}

/* ---- the agent choice: one for the whole site, remembered ---- */

const SYNTAX_SAID: Record<Syntax, string> = {
  slash: 'Example prompts now start with a slash.',
  dollar: 'Example prompts now start with a dollar sign, for Codex.',
  name: 'Example prompts now ask for the skill by name, for Gemini CLI.',
};
const isSyntax = (value: string | null): value is Syntax => (SYNTAXES as readonly (string | null)[]).includes(value);

function savedSyntax(): Syntax {
  let saved: string | null = null;
  try {
    saved = window.localStorage.getItem(SYNTAX_KEY);
  } catch {
    // Storage is off, as in some private modes: the default form.
  }
  return isSyntax(saved) ? saved : DEFAULT_SYNTAX;
}

function showSyntax(syntax: Syntax) {
  if (syntax === DEFAULT_SYNTAX) root.removeAttribute('data-syn');
  else root.setAttribute('data-syn', syntax);
  for (const input of all<HTMLInputElement>('.syn-in')) input.checked = input.value === syntax;
}

function enableSyntax() {
  for (const input of all<HTMLInputElement>('.syn-in')) {
    input.addEventListener('change', () => {
      if (!input.checked || !isSyntax(input.value)) return;
      try {
        window.localStorage.setItem(SYNTAX_KEY, input.value);
      } catch {
        // Storage is off: the choice lasts for this page.
      }
      showSyntax(input.value);
      say(SYNTAX_SAID[input.value]);
    }, { signal });
  }
  showSyntax(savedSyntax());
}

/* ---- a block that scrolls sideways must be reachable by keyboard ---- */

function fitBlocks() {
  for (const pre of all('pre[data-name]')) {
    const scrolls = pre.scrollWidth > pre.clientWidth + 1;
    if (scrolls && !pre.hasAttribute('tabindex')) {
      pre.setAttribute('tabindex', '0');
      pre.setAttribute('role', 'region');
      pre.setAttribute('aria-label', pre.dataset['name'] ?? '');
    } else if (!scrolls && pre.hasAttribute('tabindex') && doc.activeElement !== pre) {
      pre.removeAttribute('tabindex');
      pre.removeAttribute('role');
      pre.removeAttribute('aria-label');
    }
  }
}

let fitQueued = false;
function queueFit() {
  if (fitQueued || signal.aborted) return;
  fitQueued = true;
  window.requestAnimationFrame(() => {
    fitQueued = false;
    // A fit queued before the page fell back is dropped: the page is back to its layout without scripts.
    if (!signal.aborted) fitBlocks();
  });
}

/* ---- tabs for the recorded runs ---- */

interface TabSet {
  readonly panels: readonly HTMLElement[];
  select(index: number, focus: boolean): void;
}
const tabSets: TabSet[] = [];
/** What enableTabs changes on a panel, only through setPanelAttribute, so fallBack can give it back. */
type PanelAttribute = 'role' | 'aria-labelledby' | 'hidden';
/** Each panel's attributes as the page was built, recorded before the first change to each. */
const panelsBefore = new Map<HTMLElement, Map<PanelAttribute, string | null>>();

/** Sets an attribute of a run's panel, or removes it (null), after recording what the page was built with. */
function setPanelAttribute(panel: HTMLElement, name: PanelAttribute, value: string | null) {
  let before = panelsBefore.get(panel);
  if (before === undefined) {
    before = new Map();
    panelsBefore.set(panel, before);
  }
  if (!before.has(name)) before.set(name, panel.getAttribute(name));
  if (value === null) panel.removeAttribute(name);
  else panel.setAttribute(name, value);
}

function enableTabs() {
  for (const list of all('.tabs[role="tablist"]')) {
    const tabs = all<HTMLButtonElement>('[role="tab"]', list);
    const shown = tabs.map((tab) => doc.getElementById(tab.getAttribute('aria-controls') ?? '')).filter((panel) => panel !== null);
    // Tabs that can't show a run would hide it, so the page goes back to its layout without scripts.
    if (shown.length !== tabs.length) throw new Error('A tab list names a panel that is not on the page.');
    const select = (index: number, focus: boolean) => {
      tabs.forEach((tab, i) => {
        const on = i === index;
        tab.setAttribute('aria-selected', String(on));
        tab.tabIndex = on ? 0 : -1;
        const panel = shown[i];
        if (panel !== undefined) setPanelAttribute(panel, 'hidden', on ? null : '');
      });
      if (focus) tabs[index]?.focus();
      queueFit();
    };
    shown.forEach((panel, i) => {
      setPanelAttribute(panel, 'role', 'tabpanel');
      const tab = tabs[i];
      if (tab !== undefined) setPanelAttribute(panel, 'aria-labelledby', tab.id);
    });
    tabs.forEach((tab, i) => tab.addEventListener('click', () => select(i, false), { signal }));
    list.addEventListener('keydown', (event) => {
      const i = tabs.findIndex((tab) => tab === doc.activeElement);
      if (i < 0) return;
      const next = { ArrowRight: (i + 1) % tabs.length, ArrowLeft: (i - 1 + tabs.length) % tabs.length, Home: 0, End: tabs.length - 1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      select(next, true);
    }, { signal });
    select(0, false);
    ready(list);
    if (list.parentElement !== null) ready(list.parentElement);
    tabSets.push({ panels: shown, select });
  }
}

/* ---- the reach filter: keep the count true, and say what changed ---- */

interface Filter {
  readonly wrap: HTMLElement;
  update(announce: boolean): void;
  clear(): void;
}
const filters: Filter[] = [];

function enableFilters() {
  for (const wrap of all('.parts-wrap')) {
    const total = all('.row', wrap).length;
    const count = wrap.querySelector('.parts-n');
    const inputs = all<HTMLInputElement>('.reach-filter input', wrap);
    const shown = () => {
      const on = inputs.find((input) => input.checked);
      return on === undefined || on.value === 'all' ? total : Number(on.dataset['count']);
    };
    const update = (announce: boolean) => {
      const n = shown();
      if (count !== null) count.textContent = String(n);
      if (announce) say(`Showing ${n} of ${total} skills.`);
    };
    const clear = () => {
      const everything = inputs.find((input) => input.value === 'all');
      if (everything !== undefined && !everything.checked) {
        everything.checked = true;
        update(true);
      }
    };
    for (const input of inputs) input.addEventListener('change', () => update(true), { signal });
    update(false);
    filters.push({ wrap, update, clear });
  }
}

/* ---- arrive at a link's target: clear the filter, show its tab, open its row ---- */

function reveal() {
  let id = '';
  try {
    id = decodeURIComponent(window.location.hash.slice(1));
  } catch {
    return;
  }
  const target = id === '' ? null : doc.getElementById(id);
  if (target === null) return;
  let moved = false;
  for (const filter of filters) {
    // A filtered-out row or group has no box: put everything back first.
    if (filter.wrap.contains(target) && target.getClientRects().length === 0) {
      filter.clear();
      moved = true;
    }
  }
  for (const set of tabSets) {
    set.panels.forEach((panel, i) => {
      if (panel.contains(target) && panel.hidden) {
        set.select(i, false);
        moved = true;
      }
    });
  }
  const row = target.closest('details');
  if (row !== null && !row.open) {
    row.open = true;
    moved = true;
  }
  if (moved) target.scrollIntoView();
}

/* ---- the small-screen menu ---- */

function enableMenu() {
  const button = doc.querySelector<HTMLButtonElement>('.menu-btn');
  const nav = doc.getElementById('site-nav');
  if (button === null || nav === null) return;
  const isOpen = () => button.getAttribute('aria-expanded') === 'true';
  const setMenu = (open: boolean) => {
    button.setAttribute('aria-expanded', String(open));
    nav.classList.toggle('open', open);
  };
  const inMenu = (node: EventTarget | null) => node instanceof Node && (nav.contains(node) || button.contains(node));
  button.addEventListener('click', () => setMenu(!isOpen()), { signal });
  nav.addEventListener('click', (event) => {
    if (event.target instanceof Element && event.target.closest('a') !== null) setMenu(false);
  }, { signal });
  // Escape closes it, and hands focus back only if focus was in the menu.
  doc.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !isOpen()) return;
    const had = inMenu(doc.activeElement);
    setMenu(false);
    if (had) button.focus();
  }, { signal });
  // It closes when focus moves on, and when the page outside it is pressed.
  doc.addEventListener('focusin', (event) => {
    if (isOpen() && !inMenu(event.target)) setMenu(false);
  }, { signal });
  doc.addEventListener('pointerdown', (event) => {
    if (isOpen() && !inMenu(event.target)) setMenu(false);
  }, { signal });
  ready(button);
}

/**
 * The page as it is without scripts, after a step below failed: the .js layout hides what only
 * this script shows (see site.css), and the tabs may already have made the runs tab panels and
 * hidden all but one. Each run shows again under its own heading.
 */
function fallBack() {
  enhancing.abort();
  root.classList.remove('js');
  for (const [panel, before] of panelsBefore) {
    for (const [name, value] of before) {
      if (value === null) panel.removeAttribute(name);
      else panel.setAttribute(name, value);
    }
  }
}

/**
 * Every enhancement or none: if a step fails, the page goes back to its layout without scripts,
 * and fallBack takes off every listener the steps before it added (enhancing). The page is marked
 * data-enhanced last, so unless all of this ran, the head script takes the .js class off again
 * once the page is parsed.
 */
export function enhance() {
  try {
    enableCopy();
    enableSyntax();
    enableTabs();
    enableFilters();
    enableMenu();
    reveal();
    fitBlocks();
    listen();
  } catch (error) {
    console.error('The page could not be enhanced, so it is shown as it is without scripts.', error);
    fallBack();
    return;
  }
  root.setAttribute(ENHANCED, '');
}

/** What the enhanced page keeps up with: its width, disclosures, links within it, and history. */
function listen() {
  window.addEventListener('resize', queueFit, { signal });
  // "toggle" does not bubble, so listen while it is captured.
  doc.addEventListener('toggle', queueFit, { capture: true, signal });
  void doc.fonts.ready.then(queueFit);
  window.addEventListener('hashchange', reveal, { signal });
  // The same link pressed twice changes no hash, so look again after any link within the page.
  doc.addEventListener('click', (event) => {
    if (event.target instanceof Element && event.target.closest('a[href^="#"]') !== null) window.setTimeout(reveal, 0);
  }, { signal });
  // Coming back to a page from history, the browser may restore the form controls: read them again.
  window.addEventListener('pageshow', () => {
    showSyntax(savedSyntax());
    for (const filter of filters) filter.update(false);
    queueFit();
  }, { signal });
}
