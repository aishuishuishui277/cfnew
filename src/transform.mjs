import { parse } from 'acorn';
import { minify } from 'terser';

const parseModule = text => parse(text, { ecmaVersion: 'latest', sourceType: 'module' });

// Encode literal code units only. Template raw text, directives, module names and regexes
// have distinct syntax or observable raw spelling, so they are outside this transform.
function encodeStrings(code, mode) {
  if (mode === 'none') return code;
  const edits = [];
  function visit(node) {
    if (!node || typeof node !== 'object' || node.directive) return;
    if (node.type === 'Literal' && typeof node.value === 'string') {
      if (mode === 'nonAscii' && !/[^\x00-\x7f]/.test(node.value)) return;
      let encoded = '"';
      for (let i = 0; i < node.value.length; i++) {
        const unit = node.value.charCodeAt(i);
        encoded += mode === 'all' || unit > 127
          ? '\\u' + unit.toString(16).padStart(4, '0')
          : JSON.stringify(node.value[i]).slice(1, -1);
      }
      edits.push([node.start, node.end, encoded + '"']);
      return;
    }
    for (const [key, value] of Object.entries(node)) {
      if (['source', 'attributes', 'specifiers', 'imported', 'exported'].includes(key)) continue;
      if (Array.isArray(value)) value.forEach(visit);
      else visit(value);
    }
  }
  visit(parseModule(code));
  // Literal ranges do not overlap. Emit a single linear pass over the source.
  edits.sort((a, b) => a[0] - b[0]);
  let cursor = 0;
  const pieces = [];
  for (const [start, end, replacement] of edits) {
    pieces.push(code.slice(cursor, start), replacement);
    cursor = end;
  }
  pieces.push(code.slice(cursor));
  return pieces.join('');
}

export async function transform(source, options) {
  if (!options || typeof options.mangle !== 'boolean' ||
      !Number.isInteger(options.passes) || options.passes < 0 || options.passes > 3 ||
      !['none', 'nonAscii', 'all'].includes(options.stringEncoding)) {
    throw new Error('Invalid profile: mangle, passes (0..3), stringEncoding required');
  }
  const result = await minify(source, {
    module: true,
    keep_fnames: true,
    keep_classnames: true,
    mangle: options.mangle ? { properties: false } : false,
    compress: options.passes ? { passes: options.passes, directives: false, unsafe: false } : false,
    format: { comments: false }
  });
  const encoded = encodeStrings(result.code, options.stringEncoding);
  parseModule(encoded);
  return encoded + '\n';
}
