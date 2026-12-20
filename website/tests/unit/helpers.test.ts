import { describe, expect, test } from 'vitest';
import { about, capitalize, listJoin, numberWord, plural } from '../../src/lib/text.ts';
import { parseDataYaml } from '../../src/lib/yaml-data.ts';

describe('text helpers', () => {
  test('write small numbers as words and larger ones as digits', () => {
    expect([0, 5, 12, 13, 17].map(numberWord)).toEqual(['zero', 'five', 'twelve', '13', '17']);
  });

  test('join lists the way a sentence would', () => {
    expect(listJoin([])).toBe('');
    expect(listJoin(['ci'])).toBe('ci');
    expect(listJoin(['ci', 'panel'])).toBe('ci and panel');
    expect(listJoin(['ci', 'panel', 'prune'], 'or')).toBe('ci, panel or prune');
  });

  test('round counts that change with every edit, and pluralize', () => {
    expect(about(21_782)).toBe('about 21,800');
    expect(about(441)).toBe('about 400');
    expect(plural(1, 'line')).toBe('1 line');
    expect(plural(1_204, 'line')).toBe('1,204 lines');
    expect(plural(2, 'Codex', 'Codexes')).toBe('2 Codexes');
    expect(capitalize('five tiers')).toBe('Five tiers');
  });
});

describe('the YAML loader for the site data', () => {
  test('reads values, quoted #s and comment lines', () => {
    const text = ["# A comment on its own line is fine.", "prompt: 'deliver Fix issue #42.'", 'count: 3', ''].join('\n');
    expect(parseDataYaml(text, 'data.yaml')).toEqual({ prompt: 'deliver Fix issue #42.', count: 3 });
  });

  test('stops on a # that YAML would read as a comment, naming the file and line', () => {
    const text = ['name: ci', 'prompt: deliver Fix issue #42.', ''].join('\n');
    expect(() => parseDataYaml(text, 'data.yaml')).toThrow(
      'data.yaml:2: "#42." after "deliver Fix issue" is a YAML comment, not part of the value. Quote the value if the # belongs to it.',
    );
  });

  test('stops on a syntax error, naming the file', () => {
    expect(() => parseDataYaml('a: [1, 2\n', 'data.yaml')).toThrow(/^data\.yaml: /);
  });
});
