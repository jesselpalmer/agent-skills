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
- **Light or dark.** The oxide pail fails on dark backgrounds (1.7:1 on near-black). On dark, use the dark logo or the icon, which carry their own oxide tile. Of the logo files, only the one-color white versions put the pail directly on a dark background.
- **Three slabs.** The logo always has a lid and two tiers. An illustration can stack more tiers. The logo never does.
- **Don't** redraw, stretch, rotate, recolor or outline the logo, add effects to it, set the name in another typeface, put the icon tile inside another tile, or place the logo on a photo or a busy background.

`source/construction.svg` shows the grid and the measurements.

## Color

Use the token names. `tokens.css` and `tokens.json` hold the values.

| Token | Hex | Use | Contrast |
| --- | --- | --- | --- |
| `oxide` | `#6B2B20` | The lead color: logo, links, primary buttons on light. On dark, a fill only: never text or a line | 9.9:1 on paper, 9.1:1 on enamel |
| `signal` | `#E05A2B` | The grip on the pail's handle. Small solid shapes only: a marker, a cursor, a status dot. Never text or thin lines | 3.5:1 on paper |
| `enamel` | `#F5EEDF` | Warm white: raised surfaces on light, everything drawn on oxide, and main text and drawn lines on dark | 9.1:1 on oxide, 15.6:1 on iron |
| `paper` | `#FBF7EE` | Light page background | |
| `iron` | `#1B1513` | Text on light backgrounds, and the dark page background | 16.9:1 on paper |
| `surface-dark` | `#361E18` | Raised surfaces on dark: iron mixed with about a third of oxide (35.5% in OKLab) | `enamel` is 13.4:1 on it |
| `gray-1` to `gray-4` | `#D9D2C5` `#A8A093` `#6F685E` `#3A3430` | `gray-1`: hairlines on light, strong secondary text on dark. `gray-2`: disabled states and hairlines on a surface on light, secondary text and strong rules on dark. `gray-3`: secondary text on light, hairlines on a surface on dark. `gray-4`: strong secondary text on light, hairlines on dark. On light, only `gray-3` and `gray-4` are for text. On dark, only `gray-1` and `gray-2` are | `gray-3` is 5.1:1 on paper, `gray-2` is 7.0:1 on iron |

The oxide ramp, `oxide-100` to `oxide-900`, gives tints and shades for hover states, tinted panels and dark themes. `oxide-700` is `oxide`. On dark, the panel tint is `surface-dark`, which is not on the ramp.

- Oxide leads. Signal is a spark: one or two small shapes on a screen, not a second brand color.
- Signal sits on oxide only as the pail's grip: in the logo and, on dark, in a drawing of the pail.

### Light and dark

A page with both themes names its colors by role. Each role has a light and a dark value, and `tokens.json` lists them under `role` by the names `tokens.css` uses, so `gray-4` is `--gray-4`. `tokens.css` does not define the roles: a page defines each role itself, such as `bg` as `paper` on light and `iron` on dark.

| Role | For | Light | Dark |
| --- | --- | --- | --- |
| `bg` | The page | `paper` | `iron` |
| `surface` | Raised surfaces: code panels, cards, the open row of a list | `enamel` | `surface-dark` |
| `plate` | The box a logo is shown in | `enamel` | `iron` |
| `ink` | Text, control outlines, the fill of a selected control (its text is `bg`) | `iron` | `enamel` |
| `ink-2` | Strong secondary text: leads, notes, captions | `gray-4` | `gray-1` |
| `ink-3` | Secondary text: labels, step numbers, the quietest text | `gray-3` | `gray-2` |
| `rule` | Hairlines on the page | `gray-1` | `gray-4` |
| `rule-2` | Hairlines on a surface | `gray-2` | `gray-3` |
| `rule-3` | The outline of a small box, such as a command and its output | `gray-3` | `gray-3` |
| `rule-strong` | Section rules, and the outlines of panels and tabs | `iron` | `gray-2` |
| `accent` | Links, section labels, prompt marks | `oxide` | `oxide-300` |
| `line` | The lines of a drawing: the pail, a numbered callout | `oxide` | `enamel` |
| `line-fill` | What a drawn piece or a callout is filled with | `paper` | `oxide` |
| `mark` | The grip on a drawn pail's handle | `signal` | `signal` |
| `band` | The one full-width band on a page | `oxide` | `oxide` |
| `on-band` | Everything drawn on the band itself, the focus ring included | `enamel` | `enamel` |
| `focus` | The keyboard focus ring. On the band itself it is `on-band` | `iron` | `enamel` |

- "On light" means on `paper` or `enamel`, and "on dark" means on `iron` or `surface-dark`. The band is the same in both themes, and a panel on it keeps its light values.
- On dark, text is `enamel`, with `gray-1` and `gray-2` for quieter text. Links are `oxide-300` (`#E59B8A`, 8.1:1 on iron). Filled buttons are `oxide-500` or lighter: a button in `oxide` would not stand out from the page. A button's text must be 4.5:1 on its fill, which `enamel` is on `oxide-500` (4.8:1) and `iron` is on `oxide-400` and lighter.
- On dark, `oxide` is a fill and never a line or a letter: it is 1.7:1 on iron. Panels are tinted with it, a drawing of the pail (an illustration, not the logo) is filled with it and drawn in `enamel`, and the band stays `oxide` in both themes.
- Don't build a dark page from `enamel` and `oxide-300` alone. It reads as cream and coral on near-black, with the lead color gone. Keep an `oxide` fill in view.
- Show a logo on `bg` or on `plate`. On dark, never on `surface`: on the tinted panel the dark logo's tile would be a tile inside a tile.
- `rule`, `rule-2` and `rule-3` are quiet on purpose and can be under 3:1, so never make one the only outline of a button, a field or a tab. Outline those in `ink` or `rule-strong`.
- Text in `ink`, `ink-2`, `ink-3` and `accent` must be at least 4.5:1 on `bg` and on `surface` in both themes, and `on-band` must be at least 4.5:1 on `band`. The closest pair is `ink-3` on `surface`: 4.8:1 on light and 6.0:1 on dark.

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
