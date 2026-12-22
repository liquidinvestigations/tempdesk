// Replaces dist/ and dist-electron/ (the renderer and the Electron main/preload bundles) in the release app.asar
// with the ones built from the patched source. The rest of the release header is kept as it is, including the
// entries of app.asar.unpacked (native modules, ripgrep, esbuild...), which stays as released next to the archive.
// Packed files get new offsets; their bytes are copied from the release archive.
// Usage: node repack-asar.mjs <release app.asar> <built source dir> <output app.asar>
// It resolves @electron/asar (for its Pickle header encoding and for the read-back check) from the built source.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const [release, built, output] = process.argv.slice(2);
const req = createRequire(path.join(built, 'package.json'));
const asar = req('@electron/asar');
const { Pickle } = req('@electron/asar/lib/pickle');
const REPLACED = ['dist', 'dist-electron'];
const BLOCK = 4 * 1024 * 1024;

const raw = asar.getRawHeader(release);
const releaseDataStart = 8 + raw.headerSize;
const header = JSON.parse(raw.headerString);

function integrity(buf) {
  const blocks = [];
  for (let i = 0; i < buf.length; i += BLOCK) {
    blocks.push(crypto.createHash('sha256').update(buf.subarray(i, i + BLOCK)).digest('hex'));
  }
  if (blocks.length === 0) blocks.push(crypto.createHash('sha256').update(buf).digest('hex'));
  return { algorithm: 'SHA256', hash: crypto.createHash('sha256').update(buf).digest('hex'), blockSize: BLOCK, blocks };
}

function builtNode(abs) {
  const st = fs.statSync(abs);
  if (st.isDirectory()) {
    const files = {};
    for (const name of fs.readdirSync(abs).sort()) {
      if (name.endsWith('.map')) continue;
      files[name] = builtNode(path.join(abs, name));
    }
    return { files };
  }
  const buf = fs.readFileSync(abs);
  const node = { size: buf.length, integrity: integrity(buf), __source: { path: abs } };
  if (st.mode & 0o100) node.executable = true;
  return node;
}

for (const dir of REPLACED) {
  if (!header.files[dir]) throw new Error(`the release archive has no ${dir}/`);
  header.files[dir] = builtNode(path.join(built, dir));
}

// New offsets for packed files, in header order; remember where each one's bytes come from.
const copies = [];
let offset = 0n;
(function assign(node) {
  for (const entry of Object.values(node.files)) {
    if (entry.files) {
      assign(entry);
    } else if (!entry.link && !entry.unpacked) {
      const source = entry.__source ?? { offset: BigInt(entry.offset) };
      delete entry.__source;
      copies.push({ source, size: entry.size });
      entry.offset = offset.toString();
      offset += BigInt(entry.size);
    }
  }
})(header);

const headerPickle = Pickle.createEmpty();
headerPickle.writeString(JSON.stringify(header));
const headerBuf = headerPickle.toBuffer();
const sizePickle = Pickle.createEmpty();
sizePickle.writeUInt32(headerBuf.length);
const sizeBuf = sizePickle.toBuffer();

fs.rmSync(output, { force: true });
const out = fs.openSync(output, 'w');
const src = fs.openSync(release, 'r');
fs.writeSync(out, sizeBuf);
fs.writeSync(out, headerBuf);
for (const c of copies) {
  let buf;
  if (c.source.path) {
    buf = fs.readFileSync(c.source.path);
  } else {
    buf = Buffer.alloc(c.size);
    fs.readSync(src, buf, 0, c.size, Number(BigInt(releaseDataStart) + c.source.offset));
  }
  fs.writeSync(out, buf);
}
fs.closeSync(src);
fs.closeSync(out);

// Check: read every packed file back through @electron/asar and compare it with the integrity in the header,
// which outside dist*/ is the release's own.
const check = JSON.parse(asar.getRawHeader(output).headerString);
let files = 0;
(function verify(node, prefix) {
  for (const [name, entry] of Object.entries(node.files)) {
    const rel = prefix ? `${prefix}/${name}` : name;
    if (entry.files) {
      verify(entry, rel);
    } else if (!entry.link && !entry.unpacked) {
      const got = crypto.createHash('sha256').update(asar.extractFile(output, rel)).digest('hex');
      if (got !== entry.integrity.hash) throw new Error(`${rel}: content does not match its integrity hash`);
      files += 1;
    }
  }
})(check, '');
const strip = (h) => JSON.stringify(h, (k, v) => (k === 'offset' ? undefined : v));
const releaseRest = { ...JSON.parse(raw.headerString).files };
const newRest = { ...check.files };
for (const dir of REPLACED) { delete releaseRest[dir]; delete newRest[dir]; }
if (strip(releaseRest) !== strip(newRest)) throw new Error('the header differs from the release outside dist*/');
console.log(`[repack] ${output}: ${files} packed files verified; header identical to the release outside ${REPLACED.join(', ')}`);
