/**
 * Copy buttons for commands. Each button keeps its place from the first paint but stays unseen
 * until this script marks it ready, and CSS removes it when scripting is off, so no page shows a
 * button that does nothing (global.css). Each button sits in a [data-command]
 * box whose [data-copy-text] element holds exactly the text the button copies, without the "$ "
 * prompt, so the fallback selection pastes into a shell as is.
 */
const RESET_AFTER_MS = 2000;
const apple = /Mac|iPhone|iPad/.test(navigator.platform);

/**
 * The live region that announces the result. It is added empty before the first click, because
 * screen readers don't announce a region that appears together with its text.
 */
function statusRegion(): HTMLElement {
  let region = document.getElementById('copy-status');
  if (region === null) {
    region = document.createElement('p');
    region.id = 'copy-status';
    region.className = 'visually-hidden';
    region.setAttribute('role', 'status');
    document.body.append(region);
  }
  return region;
}

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (error) {
    // Insecure pages have no navigator.clipboard, and browsers can refuse the write.
    console.debug('Clipboard write failed; selecting the command instead.', error);
    return false;
  }
}

/** Select the command so it can be copied by hand. Returns false if there was nothing to select. */
function selectCommand(button: HTMLButtonElement): boolean {
  const text = button.closest('[data-command]')?.querySelector('[data-copy-text]');
  const selection = window.getSelection();
  if (text === null || text === undefined || selection === null) return false;
  const range = document.createRange();
  range.selectNodeContents(text);
  selection.removeAllRanges();
  selection.addRange(range);
  return true;
}

function outcome(copied: boolean, selected: boolean): { label: string; message: string } {
  const keys = apple ? 'Command+C' : 'Ctrl+C';
  if (copied) return { label: 'Copied', message: 'Copied to the clipboard.' };
  if (selected) return { label: `Press ${keys}`, message: `Copy failed. The command is selected; press ${keys} to copy it.` };
  return { label: 'Copy failed', message: 'Copy failed. Select the command and copy it.' };
}

export function enableCopyButtons(root: ParentNode = document) {
  const buttons = root.querySelectorAll<HTMLButtonElement>('button[data-copy]');
  if (buttons.length === 0) return;
  const region = statusRegion();
  for (const button of buttons) {
    if (button.dataset['ready'] === 'true') continue;
    button.dataset['ready'] = 'true';
    const idle = button.textContent?.trim() ?? 'Copy';
    let timer: number | undefined;
    button.addEventListener('click', async () => {
      const copied = await copy(button.dataset['copy'] ?? '');
      const { label, message } = outcome(copied, !copied && selectCommand(button));
      button.textContent = label;
      button.dataset['state'] = copied ? 'copied' : 'failed';
      region.textContent = message;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        button.textContent = idle;
        delete button.dataset['state'];
      }, RESET_AFTER_MS);
    });
  }
}
