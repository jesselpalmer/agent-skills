/**
 * The header menu on small screens is a popover the Menu button opens without script. This closes
 * it when a link in it is chosen, which matters for links within the page, such as Runs on the home
 * page, where no new page replaces it.
 */
export function enableMenu() {
  const menu = document.getElementById('site-menu');
  if (menu === null || typeof menu.hidePopover !== 'function') return;
  menu.addEventListener('click', (event) => {
    if (event.target instanceof Element && event.target.closest('a') && menu.matches(':popover-open')) menu.hidePopover();
  });
}
