// Run after integrating the CRM entry and replay. The output is a NEW directory.
// Usage: node web/prepare-replay.mjs /path/to/new/crm
// Then copy an 8-step recording.json beside index.html, outside Git.
// The owner's recorder file opens as-is. The identified fixture
// provas/[M-055 CRM] EXEMPLO-TESTE-08970b0.json also needs ?allowFixture=1.
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { resolve, dirname } from 'node:path';

const web = fileURLToPath(new URL('.', import.meta.url));
const args = process.argv.slice(2);
if (args.length !== 1 || !args[0]) throw new Error('Expected a new destination directory');
const out = resolve(args[0]);
const entries = new Map();
function include(dest, src = dest, changes = []) {
  entries.set(dest, { src, changes });
}
include('index.html', 'crm/index.html', [
  ['url("/fonts/', 'url("./fonts/', 3],
  ['</head>', '  <link rel="stylesheet" href="./src/replay/replay.css">\n</head>', 1],
]);
include('entry.js', 'crm/entry.js', [['"../src/', '"./src/', 2]]);
include('check.js', 'crm/check.js');
include('src/lib/i18n.js');
include('src/replay/index.js', 'src/replay/index.js', [['import "./replay.css";', '', 1]]);
for (const name of ['check.js', 'view.js', 'replay.css']) include('src/replay/' + name);
for (const name of ['Inter-Regular.woff2', 'Inter-SemiBold.woff2', 'Inter-Bold.woff2', 'LICENSE']) {
  include('fonts/' + name, 'public/fonts/' + name);
}

// Read and check the exact source layout before creating anything. Never copy
// the surrounding checkout, a recording, or an example into the public tree.
const files = new Map();
for (const [dest, {src, changes}] of entries) {
  let data = await readFile(resolve(web, src));
  for (const [from, to, count] of changes) {
    const parts = data.toString().split(from);
    if (parts.length !== count + 1) throw new Error('Unexpected source layout in ' + src);
    data = parts.join(to);
  }
  files.set(dest, data);
}
await mkdir(out);
for (const [name, data] of files) {
  const target = resolve(out, name);
  await mkdir(dirname(target), {recursive: true});
  await writeFile(target, data, {flag: 'wx'});
}
console.log('Static files prepared. Copy recording.json beside index.html outside Git. A recorder file opens directly; the identified fixture needs ?allowFixture=1.');
