import { readdir, readFile } from 'node:fs/promises';
import path from 'node:path';

const ROOT = path.resolve(process.argv[2] ?? '.');
const SKIP = new Set(['.git', 'node_modules', 'dist', 'build', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.venv']);
const BINARY = new Set(['.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.zip', '.gz', '.whl', '.tar']);
const TERMS = [
  String.fromCharCode(0x5360, 0x4f4d),
  'place' + 'holder',
  'lorem' + ' ipsum',
  'TO' + 'DO',
  'xx' + 'xx',
  'local' + 'host',
  '127.0.' + '0.1',
  'cp' + 'h_',
  'Bear' + 'er',
];
const HEX40 = /[0-9a-fA-F]{40}/;

async function* walk(dir) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    if (SKIP.has(entry.name)) continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      yield* walk(full);
    } else if (entry.isFile()) {
      yield full;
    }
  }
}

let files = 0;
let hits = 0;
for await (const file of walk(ROOT)) {
  if (BINARY.has(path.extname(file).toLowerCase())) continue;
  const text = await readFile(file, 'utf8').catch(() => '');
  if (!text) continue;
  files += 1;
  const rel = path.relative(ROOT, file);
  const lines = text.split(/\r?\n/);
  lines.forEach((line, index) => {
    for (const term of TERMS) {
      if (line.includes(term)) {
        hits += 1;
        console.log(`HIT term=${term} file=${rel} line=${index + 1}: ${line.trim().slice(0, 120)}`);
      }
    }
    if (HEX40.test(line)) {
      hits += 1;
      console.log(`HIT term=hex40 file=${rel} line=${index + 1}`);
    }
  });
}
console.log(`SCANNED files=${files} hits=${hits}`);
process.exit(hits === 0 ? 0 : 1);
