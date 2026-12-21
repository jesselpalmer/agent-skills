import { LineCounter, parseDocument, visit } from 'yaml';

/**
 * Parse one of the site's own YAML data files. In YAML a " #" after a value starts a comment, which
 * silently cuts a value such as `prompt: deliver Fix issue #42.` to "deliver Fix issue". So a
 * comment on the same line as a value stops the build: quote the value if the # belongs to it.
 * Comments on lines of their own are fine.
 */
export function parseDataYaml(text: string, file: string): unknown {
  const lines = new LineCounter();
  const doc = parseDocument(text, { lineCounter: lines });
  const [error] = doc.errors;
  if (error !== undefined) throw new Error(`${file}: ${error.message}`);
  const problems: string[] = [];
  visit(doc, {
    Scalar(_key, node) {
      if (node.comment === undefined || node.comment === null) return;
      const line = node.range ? lines.linePos(node.range[0]).line : '?';
      problems.push(
        `${file}:${line}: "#${node.comment}" after ${JSON.stringify(node.value)} is a YAML comment, not part of the value. Quote the value if the # belongs to it.`,
      );
    },
  });
  if (problems.length > 0) throw new Error(problems.join('\n'));
  return doc.toJS();
}
