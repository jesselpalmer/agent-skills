/**
 * Links to a file or folder of this repository, such as
 * https://github.com/jesselpalmer/codepail/blob/<commit>/README.md#install. The site pins them to
 * the commit it describes; links to main are accepted too. check-links.mjs verifies them offline
 * against the checkout; check-external-links.mjs fetches every other link.
 * Groups: 1 is blob or tree, 2 the commit or main, 3 the path (undefined for the repository's root
 * with no slash after the commit), 4 the fragment.
 */
export const repositoryFileLink =
  /^https:\/\/github\.com\/jesselpalmer\/codepail\/(blob|tree)\/([0-9a-f]{40}|main)(?:\/([^#?]*))?(?:\?plain=1)?(?:#(.*))?$/;
