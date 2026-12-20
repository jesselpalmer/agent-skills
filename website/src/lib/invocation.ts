import type { InvocationRow } from './repo/index.ts';

/**
 * How to type a skill in each agent, following the README's "How to run a skill" table. Agents
 * with a prefix get the README's example with that prefix; agents that run skills by name get a
 * plain request, because the README gives no fixed wording for them.
 */
export type AgentInvocation =
  | { agents: readonly string[]; style: 'slash' | 'dollar'; /** The text to type. */ command: string }
  | { agents: readonly string[]; style: 'name'; /** A short instruction, since there is nothing fixed to type. */ hint: string };

export function invocationsFor(name: string, args: string, rows: readonly InvocationRow[]): AgentInvocation[] {
  const text = args ? `${name} ${args}` : name;
  return rows.map((row): AgentInvocation => {
    switch (row.style) {
      case 'slash':
        return { agents: row.agents, style: row.style, command: `/${text}` };
      case 'dollar':
        return { agents: row.agents, style: row.style, command: `$${text}` };
      case 'name':
        return { agents: row.agents, style: row.style, hint: `Ask for the ${name} skill by name${args ? ', then say what you want' : ''}.` };
    }
  });
}
