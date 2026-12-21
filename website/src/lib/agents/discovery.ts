import { skillArchives } from './archive.ts';
import type { Repository } from '../repo/index.ts';

/**
 * The index an agent or a skills installer reads at /.well-known/agent-skills/index.json, in the
 * Agent Skills discovery format, version 0.2.0. Every Codepail skill folder holds more than its
 * SKILL.md (at least agents/openai.yaml), so each is listed as an archive. The URL of each archive
 * is relative, so it resolves against the index wherever the site is served.
 */
export const DISCOVERY_SCHEMA = 'https://schemas.agentskills.io/discovery/0.2.0/schema.json';
export const DISCOVERY_PATH = '/.well-known/agent-skills/index.json';

/** A skill name the discovery format accepts: lowercase letters, digits and single hyphens, 1 to 64 characters. */
const NAME = /^(?!.*--)[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$/;
const MAX_DESCRIPTION = 1024;

export interface DiscoveryEntry {
  readonly name: string;
  readonly type: 'archive';
  readonly description: string;
  readonly url: string;
  readonly digest: string;
}

export function discoveryIndex(repo: Repository): { $schema: string; skills: DiscoveryEntry[] } {
  const skills = skillArchives(repo).map(({ skill, file, digest }): DiscoveryEntry => {
    if (!NAME.test(skill.name)) throw new Error(`The skill name ${skill.name} doesn't fit the discovery format's name rule.`);
    if (skill.description.length > MAX_DESCRIPTION) throw new Error(`skills/${skill.name}: the description is over ${MAX_DESCRIPTION} characters.`);
    return { name: skill.name, type: 'archive', description: skill.description, url: file, digest };
  });
  return { $schema: DISCOVERY_SCHEMA, skills };
}
