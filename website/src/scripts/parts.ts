/**
 * The parts list's enhancements. Without this script the list is complete and every row opens; with
 * it, the reach legend becomes a set of filter toggles, the list's example prompts can be shown as
 * /name or $name, and a link to a row (#part-ci) opens that row, clearing a filter that hides it.
 */

/** Sent to a parts list to clear its filter, so a row someone linked to can be shown. */
const SHOW_ALL = 'codepail:show-all';
const statusText = (shown: number, total: number) => (shown === total ? `Showing all ${total} skills.` : `Showing ${shown} of ${total} skills.`);

function enableFilter(parts: HTMLElement) {
  const keys = [...parts.querySelectorAll<HTMLElement>('[data-reach-key]')];
  const showAll = parts.querySelector<HTMLButtonElement>('[data-show-all]');
  const status = parts.querySelector<HTMLElement>('[data-parts-status]');
  const rows = [...parts.querySelectorAll<HTMLElement>('.part[data-reach]')];
  const groups = [...parts.querySelectorAll<HTMLElement>('.parts-group')];
  if (keys.length === 0 || showAll === null || status === null) return;

  const toggles = keys.map((key) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'toggle';
    button.dataset['reach'] = key.dataset['reachKey'] ?? '';
    button.setAttribute('aria-pressed', 'false');
    button.append(...key.childNodes);
    key.replaceWith(button);
    return button;
  });
  const apply = () => {
    const chosen = new Set(toggles.filter((t) => t.getAttribute('aria-pressed') === 'true').map((t) => t.dataset['reach']));
    let shown = 0;
    for (const row of rows) {
      const visible = chosen.size === 0 || chosen.has(row.dataset['reach']);
      row.hidden = !visible;
      if (visible) shown += 1;
    }
    for (const group of groups) group.hidden = group.querySelector('.part:not([hidden])') === null;
    // aria-disabled rather than disabled, so the button keeps focus after it clears the filter.
    showAll.setAttribute('aria-disabled', String(chosen.size === 0));
    status.textContent = statusText(shown, rows.length);
  };
  for (const toggle of toggles) {
    toggle.addEventListener('click', () => {
      toggle.setAttribute('aria-pressed', String(toggle.getAttribute('aria-pressed') !== 'true'));
      apply();
    });
  }
  const clear = () => {
    for (const toggle of toggles) toggle.setAttribute('aria-pressed', 'false');
    apply();
  };
  showAll.addEventListener('click', () => {
    if (showAll.getAttribute('aria-disabled') !== 'true') clear();
  });
  parts.addEventListener(SHOW_ALL, clear);
}

/**
 * Show the list's example prompts with the chosen prefix, and copy them that way too. Prompts
 * elsewhere keep their own form: the cover shows both, and a recorded run shows what was typed.
 */
function enableSyntax(parts: HTMLElement) {
  const switcher = parts.querySelector<HTMLElement>('[data-syntax]');
  if (switcher === null) return;
  const buttons = [...switcher.querySelectorAll<HTMLButtonElement>('button[data-prefix]')];
  const choose = (prefix: string) => {
    for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset['prefix'] === prefix));
    for (const prompt of parts.querySelectorAll<HTMLElement>('[data-agent-prompt]')) {
      const text = `${prefix}${prompt.dataset['agentPrompt'] ?? ''}`;
      // The prompt's first word holds the prefix. Change only that, keeping the line's word breaks.
      const first = prompt.querySelector('.line .nw') ?? prompt.querySelector('.line') ?? prompt;
      first.textContent = (first.textContent ?? '').replace(/^[/$]/, prefix);
      const copy = prompt.closest('[data-command]')?.querySelector<HTMLButtonElement>('button[data-copy]');
      if (copy) copy.dataset['copy'] = text;
    }
  };
  for (const button of buttons) button.addEventListener('click', () => choose(button.dataset['prefix'] ?? '/'));
}

/**
 * Open the row a link points to, such as #part-ci from the drawing's key. If a filter hides the
 * row, clear the filter first (the status line announces it), then bring the row into view.
 */
function openRow(id: string) {
  const row = document.getElementById(id);
  const details = row?.querySelector('details');
  if (!row || !details) return;
  const hidden = row.closest('[hidden]') !== null;
  if (hidden) row.closest('[data-parts]')?.dispatchEvent(new Event(SHOW_ALL));
  details.open = true;
  if (hidden) row.scrollIntoView({ block: 'start' });
}

function openFromHash() {
  const id = decodeURIComponent(location.hash.slice(1));
  if (id.startsWith('part-')) openRow(id);
}

export function enableParts() {
  for (const parts of document.querySelectorAll<HTMLElement>('[data-parts]')) {
    if (parts.dataset['enhanced'] === 'true') continue;
    enableFilter(parts);
    enableSyntax(parts);
    // CSS shows the controls only now, so a failed script leaves no control that does nothing.
    parts.dataset['enhanced'] = 'true';
  }
  openFromHash();
  window.addEventListener('hashchange', openFromHash);
  // A second click on the same link changes no hash, so open the row on click as well.
  document.addEventListener('click', (event) => {
    const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>('a[href^="#part-"]') : null;
    if (link) openRow(decodeURIComponent(link.hash.slice(1)));
  });
}
