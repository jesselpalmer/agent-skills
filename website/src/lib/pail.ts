/**
 * Fig. 1: the pail, exploded. A front elevation built from the skill data: a wire frame and bail,
 * a domed lid, and one tier per job, each holding one bar per skill drawn to the word count of its
 * SKILL.md. Adding or removing a skill or a job changes the drawing with no hand edits.
 *
 * Units are SVG user units. The tiers taper toward the base, as in the logo, with tight top
 * corners and rounder bottom ones.
 */

export interface PailBar {
  readonly skill: string;
  readonly x: number;
  readonly y: number;
  readonly width: number;
  readonly height: number;
}

export interface PailTier {
  readonly number: number;
  /** The tier's outline. */
  readonly path: string;
  /** The rolled rim along its top edge. */
  readonly rim: { x: number; y: number; width: number; height: number };
  /** The brackets that hold the tier on the two rods. */
  readonly lugs: readonly { x: number; y: number; width: number; height: number }[];
  readonly bars: readonly PailBar[];
  readonly balloon: { cx: number; cy: number; r: number };
  /** Leader from the balloon to the tier wall. */
  readonly leader: { x1: number; x2: number; y: number };
  /** Vertical centre of the tier, as a whole percentage of the drawing's height (0 to 100), for the HTML key. */
  readonly middle: number;
  /** How far the tier sits from its place when the pail is assembled, for the opening animation. */
  readonly stacked: number;
}

export interface PailDrawing {
  readonly width: number;
  readonly height: number;
  readonly centreX: number;
  readonly bail: string;
  readonly grip: { x: number; y: number; width: number; height: number; r: number };
  readonly rods: readonly { x: number; y1: number; y2: number }[];
  readonly lid: string;
  readonly lidRim: { x: number; y: number; width: number; height: number };
  readonly tiers: readonly PailTier[];
}

export interface PailJob {
  readonly number: number;
  readonly skills: readonly { readonly name: string; readonly words: number }[];
}

const WIDTH = 376;
const CENTRE = 172;
const ROD = 148; // Distance from the centre to each rod.
const TIER_TOP = 172; // Top of the first tier.
const TIER_HEIGHT = 96;
const GAP = 36; // Space between parts in the exploded view.
const LID_RIM_BOTTOM = TIER_TOP - GAP - 14;
const TIER_WIDTH = 264; // Width of the first tier's top edge.
const TAPER = 8; // Each tier is this much narrower than the one above.
const SLOPE = 4; // Each side of a tier leans in by this much from top to bottom.
const RIM = 6;
const MAX_BAR_WIDTH = 26; // Bars are this wide unless a crowded tier needs them narrower.
const MIN_BAR_WIDTH = 8;
const BAR_GAP = 12;
const FLOOR = 10; // Wall thickness under the bars.
const HEADROOM = 6; // Space between the tallest bar and the rim.
const BALLOON_R = 18;

const round = (n: number) => Math.round(n * 100) / 100;

/** A tier: tapered sides, corners of radius 2 at the top and 9 at the bottom. */
function tierPath(x: number, y: number, top: number, height: number): string {
  const bottom = top - SLOPE * 2;
  const left = x + SLOPE;
  const r = 9;
  const t = 2;
  return [
    `M${round(x + t)} ${y}`,
    `H${round(x + top - t)}`,
    `Q${round(x + top)} ${y} ${round(x + top)} ${y + t}`,
    `L${round(left + bottom)} ${y + height - r}`,
    `Q${round(left + bottom)} ${y + height} ${round(left + bottom - r)} ${y + height}`,
    `H${round(left + r)}`,
    `Q${round(left)} ${y + height} ${round(left)} ${y + height - r}`,
    `L${round(x)} ${y + t}`,
    `Q${round(x)} ${y} ${round(x + t)} ${y}Z`,
  ].join(' ');
}

/** Width of tier i's top edge: each tier is narrower than the one above. */
const tierWidth = (i: number) => TIER_WIDTH - i * TAPER;

/**
 * One bar width for the whole drawing: as wide as the most crowded tier allows, up to
 * MAX_BAR_WIDTH. The bars stand on a tier's floor, where its sides have leaned in, with a gap's
 * room at each end. A tier too crowded for bars MIN_BAR_WIDTH wide stops the build.
 */
function barWidthFor(jobs: readonly PailJob[]): number {
  let width = MAX_BAR_WIDTH;
  jobs.forEach((job, i) => {
    const count = job.skills.length;
    if (count === 0) return;
    const room = tierWidth(i) - SLOPE * 2 - 2 * BAR_GAP;
    const fits = (room - (count - 1) * BAR_GAP) / count;
    if (fits < MIN_BAR_WIDTH) {
      throw new Error(`Fig. 1: tier ${job.number} has ${count} skills, too many to draw. Widen the tiers in src/lib/pail.ts.`);
    }
    width = Math.min(width, fits);
  });
  return Math.floor(width);
}

export function pailDrawing(jobs: readonly PailJob[]): PailDrawing {
  const most = Math.max(...jobs.flatMap((job) => job.skills.map((skill) => skill.words)));
  const tallest = TIER_HEIGHT - RIM - HEADROOM - FLOOR;
  const barWidth = barWidthFor(jobs);
  const height = TIER_TOP + jobs.length * (TIER_HEIGHT + GAP) - GAP + 20;
  const left = CENTRE - ROD;
  const right = CENTRE + ROD;

  const tiers = jobs.map((job, i): PailTier => {
    const top = tierWidth(i);
    const x = CENTRE - top / 2;
    const y = TIER_TOP + i * (TIER_HEIGHT + GAP);
    const floor = y + TIER_HEIGHT - FLOOR;
    const span = job.skills.length * barWidth + (job.skills.length - 1) * BAR_GAP;
    const start = CENTRE - span / 2;
    const bars = job.skills.map((skill, j) => {
      const barHeight = Math.max(3, (skill.words / most) * tallest);
      return {
        skill: skill.name,
        x: round(start + j * (barWidth + BAR_GAP)),
        y: round(floor - barHeight),
        width: barWidth,
        height: round(barHeight),
      };
    });
    const middle = y + TIER_HEIGHT / 2;
    // Assembled, the tiers sit tight under the lid's rim; exploded, they hang a gap apart.
    const assembledTop = LID_RIM_BOTTOM + i * TIER_HEIGHT;
    return {
      number: job.number,
      path: tierPath(x, y, top, TIER_HEIGHT),
      rim: { x: round(x - 3), y: y - 1, width: top + 6, height: RIM },
      lugs: [
        { x: left, y: y + 4, width: round(x - left - 1), height: 7 },
        { x: round(x + top + 1), y: y + 4, width: round(right - (x + top) - 1), height: 7 },
      ],
      bars,
      balloon: { cx: right + 32, cy: middle, r: BALLOON_R },
      leader: { x1: right + 32 - BALLOON_R, x2: round(x + top - SLOPE), y: middle },
      middle: round((middle / height) * 100),
      stacked: assembledTop - y,
    };
  });

  const lidY = LID_RIM_BOTTOM - 2; // The lid's rim runs from lidY - 6 to lidY + 2.
  const lidWidth = TIER_WIDTH - 8;
  const lidX = CENTRE - lidWidth / 2;
  return {
    width: WIDTH,
    height,
    centreX: CENTRE,
    // The bail: an arch between the rods, rising to the grip.
    bail: `M${left} 104 V78 C${left} 30 ${CENTRE - 70} 22 ${CENTRE - 40} 22 H${CENTRE + 40} C${CENTRE + 70} 22 ${right} 30 ${right} 78 V104`,
    grip: { x: CENTRE - 30, y: 13, width: 60, height: 18, r: 9 },
    rods: [
      { x: left, y1: 104, y2: height - 12 },
      { x: right, y1: 104, y2: height - 12 },
    ],
    lid: `M${lidX} ${lidY - 6} C${lidX} ${lidY - 34} ${lidX + 34} ${lidY - 44} ${CENTRE - 60} ${lidY - 44} H${CENTRE + 60} C${lidX + lidWidth - 34} ${lidY - 44} ${lidX + lidWidth} ${lidY - 34} ${lidX + lidWidth} ${lidY - 6}Z`,
    lidRim: { x: lidX - 6, y: lidY - 6, width: lidWidth + 12, height: 8 },
    tiers,
  };
}
