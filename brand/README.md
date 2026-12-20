# Codepail brand

![The Codepail brand sheet: logo, icon, colors and type](overview.png)

Codepail is named for the lunch pail you carry to work every day: nothing fancy, packed with what the job needs. The mark is a stacked pail, a lid and two tiers under one wire handle with a grip.

Write the name as Codepail, one word with a capital C. The logo sets it in lowercase.

## Which file to use

| Where | File |
| --- | --- |
| Light backgrounds: site header, docs | `logo/codepail-logo.svg` |
| Dark backgrounds | `logo/codepail-logo-dark.svg` |
| Square or narrow spaces, and the centered header of the repository README | `logo/codepail-logo-stacked.svg`, `logo/codepail-logo-stacked-dark.svg` |
| Avatars, app icons, anywhere you don't control the background | `logo/codepail-icon.svg` (rounded), or `logo/codepail-icon-square.svg` for hosts that crop or round it themselves |
| The pail on its own, on a light background | `logo/codepail-mark.svg` |
| The name on its own | `logo/codepail-wordmark.svg`, `logo/codepail-wordmark-dark.svg` |
| One color: print, engraving, stamps | the `-mono-black.svg` and `-mono-white.svg` versions |
| Browser tabs and home screens | everything in `favicon/` |
| Link previews | `social/github-social-preview.png` (1280 x 640), `social/og-image.png` (1200 x 630) |
| Places that need a PNG | `png/` |

The SVG files are the sources. Every shape is a plain path with an `id`, and the name is drawn as outlines, so the files open in any vector editor and need no fonts installed. The PNG files are exports of them.

The repository README opens with the stacked logo, centered as its heading, and GitHub shows the right one in the light and dark themes. A width of 191 draws the pail at 96 px, one of the sharpest sizes:

```html
<h1 align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/logo/codepail-logo-stacked-dark.svg"><img src="brand/logo/codepail-logo-stacked.svg" alt="Codepail" width="191"></picture></h1>
```

For a horizontal logo elsewhere on GitHub, use `logo/codepail-logo.svg` and `logo/codepail-logo-dark.svg` the same way, with `height="64"`.

GitHub's social preview is not read from the repository. Upload `social/github-social-preview.png` in the repository's settings, under Social preview.

## Logo rules

- **Clear space.** Keep a margin of one quarter of the logo's height on every side. That is the width of the grip.
- **Smallest sizes.** Logo: 20 px tall. Icon and mark: 16 px, using the 16 px drawings (`favicon/icon.svg` and `source/codepail-mark-16.svg`), which are set pixel by pixel.
- **Sharpest sizes.** The mark is drawn on a 64-unit grid with a 4-unit wire and 4-unit gaps, so it lands on whole pixels at 32 px and its multiples. Prefer 32, 64, 96 or 128 px.
- **Light or dark.** The oxide pail fails on dark backgrounds (1.7:1 on near-black). On dark, use the dark logo or the icon, which carry their own oxide tile. The only pail that sits straight on a dark background is the one-color white version.
- **Three slabs.** The logo always has a lid and two tiers. An illustration can stack more tiers. The logo never does.
- **Don't** redraw, stretch, rotate, recolor or outline the logo, add effects to it, set the name in another typeface, put the icon tile inside another tile, or place the logo on a photo or a busy background.

`source/construction.svg` shows the grid and the measurements.

## Color

Use the token names. `tokens.css` and `tokens.json` hold the values.

| Token | Hex | Use | Contrast |
| --- | --- | --- | --- |
| `oxide` | `#6B2B20` | The lead color: logo, links, primary buttons | 9.9:1 on paper, 9.1:1 on enamel |
| `signal` | `#E05A2B` | The grip. Small solid shapes only: a marker, a cursor, a status dot. Never text or thin lines | 3.5:1 on paper |
| `enamel` | `#F5EEDF` | Warm white: raised surfaces, and everything drawn on oxide or on dark | 9.1:1 on oxide, 15.6:1 on iron |
| `paper` | `#FBF7EE` | Light page background | |
| `iron` | `#1B1513` | Text on light backgrounds, and the dark page background | 16.9:1 on paper |
| `gray-1` to `gray-4` | `#D9D2C5` `#A8A093` `#6F685E` `#3A3430` | Hairlines, disabled states, secondary text, strong secondary text. Only `gray-3` and `gray-4` are for text | `gray-3` is 5.1:1 on paper |

The oxide ramp, `oxide-100` to `oxide-900`, gives tints and shades for hover states, tinted panels and dark themes. `oxide-700` is `oxide`.

- Oxide leads. Signal is a spark: one or two small shapes on a screen, not a second brand color.
- Signal sits on oxide only inside the logo.
- On dark backgrounds, text is `enamel`, links are `oxide-300` (`#E59B8A`, 8.1:1 on iron), and filled buttons are `oxide-500` or lighter.

## Type

| Role | Face | Setting |
| --- | --- | --- |
| The name | Archivo | ExtraBold, width 125, lowercase. Use the wordmark files instead of typing it |
| Headings | Archivo | ExtraBold or Bold, width 100 to 112 |
| Text | Archivo | Regular and Medium, width 100 |
| Labels | Archivo | SemiBold, width 125, capitals, letter-spacing 0.09em |
| Code | JetBrains Mono | Regular and Bold |

Archivo is a variable font with weight and width axes, so one file covers every role above. Both families are free under the SIL Open Font License 1.1 and can be self-hosted: [Archivo](https://github.com/Omnibus-Type/Archivo) by Omnibus-Type and [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) by JetBrains.

## Favicons

Copy the files in `favicon/` to the root of the site and add the lines from `favicon/head.html`:

```html
<link rel="icon" href="/favicon.ico" sizes="32x32">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#6B2B20">
```

`favicon.ico` holds 16, 32 and 48 px. `icon-mask.png` is the full-bleed version for Android's shaped icons.

## Supporting shape

The tier is the brand's building block: a slab with tight top corners and rounder bottom corners, such as `border-radius: 2px 2px 8px 8px`, stacked with even gaps. It suits lists of skills, steps and cards.
