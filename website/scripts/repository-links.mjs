/**
 * Links to a file or folder of this repository on its main branch, such as
 * https://github.com/jesselpalmer/codepail/blob/main/README.md#install. check-links.mjs verifies
 * these offline against the checkout; check-external-links.mjs fetches every other link.
 * Groups: 1 is blob or tree, 2 the path, 3 the fragment.
 */
export const repositoryFileLink = /^https:\/\/github\.com\/jesselpalmer\/codepail\/(blob|tree)\/main\/([^#?]*)(?:#(.*))?$/;
