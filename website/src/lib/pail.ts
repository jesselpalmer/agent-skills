import { pailLid, svgNumber as n } from './brand.ts';

/**
 * Fig. 1: the pail, opened up. The brand's bail, lid and grip (src/assets/pail-five-tier.svg)
 * over one outlined tier per job, and in each tier one reach mark per skill, so the drawing
 * shows what the list beside it shows: how far each skill can reach when you add no limits.
 *
 * Each piece is its own small SVG, laid out by CSS as one row of a grid with its key beside it
 * (Fig1.astro), so text zoom, a longer key or another job only makes a row taller. Nothing is
 * positioned by hand. Units are figure units: the brand's 64-unit grid times SCALE.
 */

/** How far a skill can reach, as its mark draws it: an empty circle, a quarter, half or full. */
export type ReachLevel = 0 | 1 | 2 | 3;

export interface FigJob {
  readonly skills: readonly { readonly name: string; readonly level: ReachLevel }[];
}

export interface FigPiece {
  /** The piece's own SVG, without the outer element's class and accessibility attributes. */
  readonly viewBox: string;
  readonly body: string;
}

export interface FigTier extends FigPiece {
  /**
   * How far the tier's side sits inside its box at mid-height, as a fraction of the box width, so
   * the leader line to its number can start at the tier (--e in site.css).
   */
  readonly edge: number;
  /** The center of each skill's mark, in the tier's own units, in skill order. */
  readonly marks: readonly { readonly name: string; readonly level: ReachLevel; readonly x: number; readonly y: number; readonly size: number }[];
  /** The tier's outline: left and right edges at the top and the bottom, in its own units. */
  readonly bounds: { readonly top: number; readonly bottom: number; readonly topHalfWidth: number; readonly bottomHalfWidth: number };
}

const WIDTH = 168; // every piece, in figure units
const SCALE = 3; // brand grid to figure units
const LID_TOP = 60; // the lid slab's top edge: 20 on the brand grid
const LID_BOTTOM = 84;
const TIER_TOP = 98; // where the first tier starts on the stacked pail
const TIER_HEIGHT = 44;
const GAP = 14;
const MARK = 16; // a reach mark's box
const MARK_GAP = 10;
const MIN_MARK = 10; // smaller than this, a mark stops reading as a quarter, half or full circle

export const FIG_WIDTH = WIDTH;

/**
 * Half the pail's width at height y on the stacked pail: 24 grid units at the lid's top edge,
 * narrowing by 1 in 16 on each side, as the brand drawing does.
 */
const halfWidth = (y: number) => 24 * SCALE - (y - LID_TOP) / 16;

/** One tier: leaning sides, top corners rt and bottom corners rb, moved up by dy into its own box. */
function slab(y0: number, y1: number, rt: number, rb: number, dy: number): string {
  const cx = WIDTH / 2;
  const pt = (x: number, y: number) => `${n(x)} ${n(y - dy)}`;
  return (
    `M${pt(cx - halfWidth(y0 + rt), y0 + rt)}` +
    `A${rt} ${rt} 0 0 1 ${pt(cx - halfWidth(y0) + rt, y0)}` +
    `L${pt(cx + halfWidth(y0) - rt, y0)}` +
    `A${rt} ${rt} 0 0 1 ${pt(cx + halfWidth(y0 + rt), y0 + rt)}` +
    `L${pt(cx + halfWidth(y1 - rb), y1 - rb)}` +
    `A${rb} ${rb} 0 0 1 ${pt(cx + halfWidth(y1) - rb, y1)}` +
    `L${pt(cx - halfWidth(y1) + rb, y1)}` +
    `A${rb} ${rb} 0 0 1 ${pt(cx - halfWidth(y1 - rb), y1 - rb)}Z`
  );
}

/** One reach mark centered on (x, y): the same shapes as ReachGlyph.astro, at any size. */
export function markShape(level: ReachLevel, x: number, y: number, size: number): string {
  const r = (size * 5.8) / 16;
  const ring = (size * 6.25) / 16;
  const fills: Record<ReachLevel, string> = {
    0: '',
    1: `<path class="mark-fill" d="M${n(x)} ${n(y)}V${n(y - r)}A${n(r)} ${n(r)} 0 0 1 ${n(x + r)} ${n(y)}z"/>`,
    2: `<path class="mark-fill" d="M${n(x)} ${n(y - r)}a${n(r)} ${n(r)} 0 0 1 0 ${n(2 * r)}z"/>`,
    3: `<circle class="mark-fill" cx="${n(x)}" cy="${n(y)}" r="${n(r)}"/>`,
  };
  return (
    `<circle class="mark-bg" cx="${n(x)}" cy="${n(y)}" r="${n(ring)}"/>${fills[level]}` +
    `<circle class="mark-ring" cx="${n(x)}" cy="${n(y)}" r="${n(ring)}"/>`
  );
}

/** The bail, lid and grip: the brand's own paths, drawn in outline. */
export function figLid(): FigPiece {
  const { bailAndLid, grip } = pailLid();
  const top = grip.y * SCALE - 2;
  const height = LID_BOTTOM + 2 - top;
  return {
    viewBox: `0 ${n(top)} ${WIDTH} ${n(height)}`,
    body:
      `<g transform="translate(${n(WIDTH / 2 - 32 * SCALE)} 0) scale(${SCALE})">` +
      `<path class="line" fill-rule="evenodd" d="${bailAndLid}"/>` +
      `<rect class="grip" x="${n(grip.x)}" y="${n(grip.y)}" width="${n(grip.width)}" height="${n(grip.height)}" rx="${n(grip.rx)}"/></g>`,
  };
}

/** Tier `index` of `count`, with one reach mark for each of the job's skills. */
export function figTier(index: number, count: number, job: FigJob): FigTier {
  const y0 = TIER_TOP + index * (TIER_HEIGHT + GAP);
  const y1 = y0 + TIER_HEIGHT;
  const last = index === count - 1;
  const dy = y0 - 1;
  const mid = (y0 + y1) / 2;
  // The bottom tier's rounder corners take more room from its floor.
  const inner = 2 * halfWidth(y1) - (last ? 36 : 20);
  const skills = job.skills.length;
  const size = Math.min(MARK, (inner - (skills - 1) * 4) / skills);
  if (size < MIN_MARK) {
    throw new Error(`Fig. 1: tier ${index + 1} has ${skills} skills, too many for its marks to read. Widen the drawing in src/lib/pail.ts.`);
  }
  const gap = Math.min(MARK_GAP, (inner - skills * size) / Math.max(1, skills - 1));
  const first = WIDTH / 2 - (skills * size + (skills - 1) * gap) / 2 + size / 2;
  const marks = job.skills.map((skill, i) => ({ name: skill.name, level: skill.level, x: first + i * (size + gap), y: mid - dy, size }));
  return {
    viewBox: `0 0 ${WIDTH} ${TIER_HEIGHT + 2}`,
    body: `<path class="line" d="${slab(y0, y1, 3, last ? 18 : 9, dy)}"/>${marks.map((m) => markShape(m.level, m.x, m.y, m.size)).join('')}`,
    edge: Math.round(((WIDTH / 2 - halfWidth(mid) - 3) / WIDTH) * 10000) / 10000,
    marks,
    bounds: { top: y0 - dy, bottom: y1 - dy, topHalfWidth: halfWidth(y0), bottomHalfWidth: halfWidth(y1) },
  };
}
