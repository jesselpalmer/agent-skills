import type { InvocationRow } from './repo/index.ts';

/**
 * How to type a skill in each agent, following the README's "How to run a skill" table. Agents
 * with a prefix get the README's example with that prefix; agents that run skills by name get a
 * plain request, because the README gives no fixed wording for them.
 */
export interface AgentInvocation {
  agents: string[];
  style: InvocationRow['style'];
  /** The text to type, or null when the agent is asked in plain words. */
  command: string | null;
  /** A short instruction for agents without a prefix. */
  hint: string | null;
}

export function invocationsFor(name: string, args: string, rows: readonly InvocationRow[]): AgentInvocation[] {
  const text = args ? `${name} ${args}` : name;
  return rows.map((row) => {
    switch (row.style) {
      case 'slash':
        return { agents: row.agents, style: row.style, command: `/${text}`, hint: null };
      case 'dollar':
        return { agents: row.agents, style: row.style, command: `$${text}`, hint: null };
      case 'name':
        return {
          agents: row.agents,
          style: row.style,
          command: null,
          hint: `Ask for the ${name} skill by name${args ? ', then say what you want' : ''}.`,
        };
    }
  });
}
