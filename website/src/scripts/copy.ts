/**
 * Copy buttons for commands. Buttons start hidden and appear only when this script runs, so a page
 * without JavaScript never shows a button that does nothing.
 */
const RESET_AFTER_MS = 2000;

function status(): HTMLElement {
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
  } catch {
    return false;
  }
}

function selectCommand(button: HTMLButtonElement) {
  const code = button.closest('[data-command]')?.querySelector('code');
  const selection = window.getSelection();
  if (code === null || code === undefined || selection === null) return;
  const range = document.createRange();
  range.selectNodeContents(code);
  selection.removeAllRanges();
  selection.addRange(range);
}

export function enableCopyButtons(root: ParentNode = document) {
  for (const button of root.querySelectorAll<HTMLButtonElement>('button[data-copy]')) {
    if (button.dataset['ready'] === 'true') continue;
    button.dataset['ready'] = 'true';
    button.hidden = false;
    const idle = button.textContent?.trim() ?? 'Copy';
    let timer: number | undefined;
    button.addEventListener('click', async () => {
      const text = button.dataset['copy'] ?? '';
      const copied = await copy(text);
      if (!copied) selectCommand(button);
      button.textContent = copied ? 'Copied' : 'Press Ctrl+C';
      button.dataset['state'] = copied ? 'copied' : 'failed';
      status().textContent = copied ? 'Copied to the clipboard.' : 'Copy failed. The command is selected; press Ctrl+C or Command+C.';
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        button.textContent = idle;
        delete button.dataset['state'];
      }, RESET_AFTER_MS);
    });
  }
}
