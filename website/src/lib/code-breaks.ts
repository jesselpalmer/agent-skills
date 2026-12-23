/**
 * Where code may break across lines: between shell words and after a slash, never at a hyphen.
 * Browsers break text after a hyphen, which splits a flag such as --dry-run into "--dry-" and
 * "run", and CSS can only turn that off for a whole element. So the page sets inline code
 * unbreakable, and code that may be too long for a line is split here into pieces: each piece
 * unbreakable, with a break allowed between them. A prompt is a sentence, so it is split the other
 * way (keepWhole): it wraps between words, and only its flags and hyphenated words of up to
 * WHOLE_NAME characters, such as a skill's name, stay whole. The text itself never changes, so
 * copying it gives exactly the command or the prompt.
 */

import { escapeHtml } from './text.ts';

/** Words split on single spaces, keeping a quoted argument such as "$(pwd -P)/skills/*" whole. */
export function shellWords(text: string): string[] {
  const words: string[] = [];
  let quote: string | undefined;
  for (const piece of text.split(' ')) {
    if (quote === undefined) words.push(piece);
    else words[words.length - 1] += ` ${piece}`;
    for (const char of piece) {
      if (quote === undefined && (char === '"' || char === "'")) quote = char;
      else if (char === quote) quote = undefined;
    }
  }
  return words;
}

const OPTION = /^--?[A-Za-z][\w-]*$/;

/** A word longer than this may also break after an underscore or a dot, as in a long test name. */
const LONG_WORD = 20;
/** A piece longer than this can break anywhere, so even a long hash never widens the page. */
export const LONG_PIECE = 28;

/**
 * The lines a piece of code may break into: each word with any option's value kept on its line
 * (-maxdepth 1, --agent codex), then split after each slash so a path can wrap at its folders.
 * Joining the pieces of each word with "" and the words with " " gives back the text.
 */
export function codeWords(text: string): string[][] {
  const words: string[] = [];
  for (const word of shellWords(text)) {
    const last = words.at(-1);
    if (last !== undefined && OPTION.test(last) && word !== '' && !word.startsWith('-')) words[words.length - 1] = `${last} ${word}`;
    else words.push(word);
  }
  return words.map(pieces);
}

/**
 * Where one word may break. A path breaks after its slashes, but a slash that starts a word or a
 * path, as in /ci, ~/ or ./, stays with what follows it. A long name without slashes, such as
 * test_unknown_agent_writes_nothing, breaks after an underscore or a dot, but not before a short
 * file extension.
 */
function pieces(word: string): string[] {
  if (word.includes('/')) return word.split(/(?<=[^\s/~.]\/)(?=[^/])/);
  if (word.length <= LONG_WORD) return [word];
  return word.split(/(?<=[^\s_.][_.])(?=[^_.])(?![A-Za-z0-9]{1,4}$)/);
}

/**
 * The longest flag or hyphenated word keepWhole keeps on one line; a longer one may break at its
 * hyphens. It must fit the narrowest line a prompt is shown in: at 320px, a prompt beside its Copy
 * button, in a recorded run on the home page or in a skill page's Try it panel, has room for 14
 * characters. Commands and code in a sentence are split by codeWords instead, with their own
 * limit, LONG_PIECE.
 */
export const WHOLE_NAME = 14;

/** One piece of a sentence from keepWhole: text that wraps as usual, or a word to keep on one line. */
export interface SentencePiece {
  readonly text: string;
  readonly whole: boolean;
}

/**
 * A sentence, such as a prompt, in pieces: each flag and each hyphenated word of up to WHOLE_NAME
 * characters, with any punctuation attached (--dry-run, highest-risk, do-the-things.), marked to
 * stay on one line, since a browser would break it after a hyphen, and the text between them as
 * one piece, which wraps between words as usual. Joining the pieces' text gives back the sentence.
 */
export function keepWhole(text: string): readonly SentencePiece[] {
  const sentence: { text: string; whole: boolean }[] = [];
  for (const part of text.split(/(\s+)/)) {
    if (part === '') continue;
    const whole = part.length <= WHOLE_NAME && (/\w-\w/.test(part) || /^--?[A-Za-z]/.test(part));
    const last = sentence.at(-1);
    if (!whole && last !== undefined && !last.whole) last.text += part;
    else sentence.push({ text: part, whole });
  }
  return sentence;
}

/** Whether code needs splitting: a short single word can simply stay on one line. */
export function needsBreaks(text: string): boolean {
  return text.includes(' ') || (text.includes('/') && text.length > 12) || text.length > LONG_WORD;
}

/** The class for one piece: unbreakable, unless it is too long for any line. */
export const pieceClass = (piece: string) => (piece.length > LONG_PIECE ? 'nw-long' : 'nw');

/** The pieces as HTML: unbreakable spans, with <wbr> inside a word and spaces between words. */
export function codeBreaksHtml(text: string): string {
  return codeWords(text)
    .map((pieces) => pieces.map((piece) => `<span class="${pieceClass(piece)}">${escapeHtml(piece)}</span>`).join('<wbr>'))
    .join(' ');
}

/**
 * Commands as CommandBlock.astro and Procedure.astro show them: one line each, after a "$" that is
 * neither read out nor copied. Every line but the last ends in a newline, which adds no empty line
 * on the page. Without it, Firefox runs the commands together when they are selected and copied.
 */
export const commandLinesHtml = (lines: readonly string[]) =>
  lines
    .map((line, i) => `<span class="cmd-line"><span class="ps" aria-hidden="true">$ </span>${codeBreaksHtml(line)}${i < lines.length - 1 ? '\n' : ''}</span>`)
    .join('');
