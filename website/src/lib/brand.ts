import { readFileSync } from 'node:fs';
import path from 'node:path';
import { readText, repoRoot } from './repo/files.ts';

/** A number for SVG markup: two decimals at most, no trailing zeros ("84", "1.5"). */
export function svgNumber(value: number): string {
  const text = value.toFixed(2).replace(/\.?0+$/, '');
  return text === '-0' || text === '' ? '0' : text;
}

function viewBoxOf(svg: string, where: string): { width: number; height: number } {
  const match = /viewBox="0 0 ([\d.]+) ([\d.]+)"/.exec(svg);
  if (match === null) throw new Error(`${where} has no viewBox starting at 0 0.`);
  return { width: Number(match[1]), height: Number(match[2]) };
}

/**
 * A brand SVG from brand/, inlined unchanged in shape and colour. Its title, ids and image role
 * are dropped, because the link around it carries the name and a page may hold it more than once.
 */
export function inlineBrandSvg(file: string, height: number, className: string): string {
  const svg = readText(repoRoot(), file);
  const { width, height: viewHeight } = viewBoxOf(svg, file);
  const open = svg.indexOf('<svg');
  const inner = svg
    .slice(svg.indexOf('>', open) + 1, svg.lastIndexOf('</svg>'))
    .replace(/<title>[\s\S]*?<\/title>/g, '')
    .replace(/<metadata>[\s\S]*?<\/metadata>/g, '')
    .replace(/\sid="[^"]*"/g, '')
    .replace(/>\s+</g, '><')
    .trim();
  const shownWidth = svgNumber((height * width) / viewHeight);
  return (
    `<svg class="${className}" viewBox="0 0 ${svgNumber(width)} ${svgNumber(viewHeight)}" width="${shownWidth}" height="${height}" ` +
    `aria-hidden="true" focusable="false">${inner}</svg>`
  );
}

/**
 * The logo, pail and name, in both brand versions: the free-standing oxide pail for the light
 * theme and the oxide tile with an enamel pail for the dark one, because oxide alone fails on
 * dark. CSS shows one (.on-light and .on-dark in site.css). 32 px tall is its sharpest small size.
 */
export function logoSvgs(height = 32, className = 'logo'): string {
  return (
    inlineBrandSvg('brand/logo/codepail-logo.svg', height, `${className} on-light`) +
    inlineBrandSvg('brand/logo/codepail-logo-dark.svg', height, `${className} on-dark`)
  );
}

/** The bail, lid and grip of the brand's five-tier reference drawing, on its 64-unit grid. */
export interface PailLid {
  readonly bailAndLid: string;
  readonly grip: { readonly x: number; readonly y: number; readonly width: number; readonly height: number; readonly rx: number };
}

export function pailLid(): PailLid {
  const file = path.join(process.cwd(), 'src', 'assets', 'pail-five-tier.svg');
  const svg = readFileSync(file, 'utf8');
  const lid = /id="bail-and-lid"[^>]*\sd="([^"]+)"/.exec(svg);
  const grip = /<rect id="grip" x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="([\d.]+)"/.exec(svg);
  if (lid?.[1] === undefined || grip === null) throw new Error(`${file} should hold the paths bail-and-lid and grip.`);
  const [x, y, width, height, rx] = grip.slice(1, 6).map(Number) as [number, number, number, number, number];
  return { bailAndLid: lid[1], grip: { x, y, width, height, rx } };
}
