// Prepares the static /crm/ page. That page opens the app.
// Usage: node web/prepare-replay.mjs /path/to/new/crm
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';

const web = fileURLToPath(new URL('.', import.meta.url));
const args = process.argv.slice(2);
if (args.length !== 1 || !args[0]) throw new Error('Expected a new destination directory');
const out = resolve(args[0]);

const index = await readFile(resolve(web, 'crm/index.html'));
const text = index.toString();
if (!text.includes('lang="en"') || !text.includes('/src/main.tsx')) {
  throw new Error('The static page must open the English app');
}
if (text.includes('data-lang') || text.includes('crm-lang')) {
  throw new Error('The static page must not offer a language switch');
}
await mkdir(out);
await writeFile(resolve(out, 'index.html'), index, { flag: 'wx' });
console.log('Static page prepared. It opens the Ambern CRM app.');
