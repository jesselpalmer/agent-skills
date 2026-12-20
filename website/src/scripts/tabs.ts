/**
 * Tabs for the recorded runs, following the WAI-ARIA tabs pattern: arrow keys move between tabs,
 * Home and End jump to the ends, and the selected tab's panel is the only one shown. Without this
 * script the panels are all shown, each with its own heading.
 */
export function enableTabs(root: ParentNode = document) {
  for (const container of root.querySelectorAll<HTMLElement>('[data-tabs]')) {
    if (container.dataset['enhanced'] === 'true') continue;
    const tablist = container.querySelector<HTMLElement>('[data-tablist]');
    const tabs = [...container.querySelectorAll<HTMLButtonElement>('[data-tab]')];
    const panels = tabs.map((tab) => document.getElementById(tab.getAttribute('aria-controls') ?? ''));
    if (tablist === null || tabs.length === 0 || panels.some((panel) => panel === null)) continue;

    panels.forEach((panel, i) => {
      if (panel === null) return;
      panel.setAttribute('role', 'tabpanel');
      panel.setAttribute('aria-labelledby', tabs[i]?.id ?? '');
      panel.tabIndex = 0;
      // The tab names the panel now, so its heading is for the page outline only.
      panel.querySelector('.demo-title')?.classList.add('visually-hidden');
    });

    const select = (index: number, focus: boolean) => {
      tabs.forEach((tab, i) => {
        const selected = i === index;
        tab.setAttribute('aria-selected', String(selected));
        tab.tabIndex = selected ? 0 : -1;
        const panel = panels[i];
        if (panel === null || panel === undefined) return;
        if (!selected) panel.querySelector('[data-player]')?.dispatchEvent(new Event('demo:stop'));
        panel.hidden = !selected;
      });
      if (focus) tabs[index]?.focus();
    };

    tabs.forEach((tab, i) => {
      tab.addEventListener('click', () => select(i, false));
      tab.addEventListener('keydown', (event) => {
        const last = tabs.length - 1;
        const next = { ArrowRight: i === last ? 0 : i + 1, ArrowLeft: i === 0 ? last : i - 1, Home: 0, End: last }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        select(next, true);
      });
    });

    tablist.hidden = false;
    container.dataset['enhanced'] = 'true';
    select(0, false);
  }
}
