/**
 * Plays a recorded run one step at a time. Without this script every step and the report are
 * simply shown. Playing starts only when asked, can be paused, and never scrolls the page: the
 * step list scrolls inside its own box, without smooth scrolling when reduced motion is set.
 */
const BASE_DELAY_MS = 1200;
const PER_CHARACTER_MS = 4;
const MAX_DELAY_MS = 3500;

const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function delayFor(step: HTMLElement): number {
  return Math.min(MAX_DELAY_MS, BASE_DELAY_MS + (step.textContent?.length ?? 0) * PER_CHARACTER_MS);
}

function enable(demo: HTMLElement) {
  const controls = demo.querySelector<HTMLElement>('[data-demo-controls]');
  const play = demo.querySelector<HTMLButtonElement>('[data-demo-play]');
  const all = demo.querySelector<HTMLButtonElement>('[data-demo-all]');
  const status = demo.querySelector<HTMLElement>('[data-demo-status]');
  const list = demo.querySelector<HTMLElement>('[data-demo-steps]');
  const report = demo.querySelector<HTMLElement>('[data-demo-report]');
  const steps = [...demo.querySelectorAll<HTMLElement>('[data-step]')];
  if (!controls || !play || !all || !status || !list || !report || steps.length === 0) return;

  let shown = 1;
  let timer: number | undefined;
  let playing = false;

  const render = () => {
    steps.forEach((step, i) => {
      step.hidden = i >= shown;
    });
    const finished = shown >= steps.length;
    report.hidden = !finished;
    demo.dataset['state'] = playing ? 'playing' : finished ? 'finished' : 'paused';
    play.textContent = playing ? 'Pause' : finished ? 'Play again' : shown > 1 ? 'Resume' : 'Play the run';
    // "Show every step" goes away once every step shows. Keep keyboard focus on the player.
    if (finished && document.activeElement === all) play.focus();
    all.hidden = finished;
  };

  const scrollToLatest = () => {
    list.scrollTo({ top: list.scrollHeight, behavior: reducedMotion() ? 'auto' : 'smooth' });
  };

  const stop = () => {
    playing = false;
    window.clearTimeout(timer);
  };

  const advance = () => {
    if (!playing) return;
    if (shown >= steps.length) {
      stop();
      render();
      status.textContent = 'Finished. The report is below the steps.';
      return;
    }
    shown += 1;
    render();
    scrollToLatest();
    timer = window.setTimeout(advance, delayFor(steps[shown - 1] as HTMLElement));
  };

  play.addEventListener('click', () => {
    if (playing) {
      stop();
      render();
      status.textContent = `Paused at step ${shown} of ${steps.length}.`;
      return;
    }
    if (shown >= steps.length) {
      shown = 1;
      list.scrollTo({ top: 0 });
    }
    playing = true;
    status.textContent = '';
    render();
    timer = window.setTimeout(advance, delayFor(steps[shown - 1] as HTMLElement));
  });

  all.addEventListener('click', () => {
    stop();
    shown = steps.length;
    render();
    status.textContent = `Showing all ${steps.length} steps and the report.`;
  });

  // Stop when the browser tab is hidden, and when tabs.ts switches to another run (demo:stop).
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && playing) {
      stop();
      render();
    }
  });
  demo.addEventListener('demo:stop', () => {
    if (playing) {
      stop();
      render();
    }
  });

  controls.hidden = false;
  demo.dataset['enhanced'] = 'true';
  render();
}

export function enableDemos(root: ParentNode = document) {
  for (const demo of root.querySelectorAll<HTMLElement>('[data-player]')) {
    if (demo.dataset['enhanced'] === 'true') continue;
    enable(demo);
  }
}
