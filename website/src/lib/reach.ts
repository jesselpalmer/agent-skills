import type { ReachLevel } from './pail.ts';
import type { ReachId } from './repo/index.ts';

/**
 * How far each reach level goes, as its mark draws it: empty for read-only, a quarter, a half, and
 * full for the skills that can push and merge. Every level has a mark, so a new level can't fall
 * back to the empty circle unnoticed.
 */
export const REACH_LEVELS = { reads: 0, asks: 1, local: 2, publishes: 3 } as const satisfies Record<ReachId, ReachLevel>;
