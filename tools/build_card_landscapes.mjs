// The landscapes of the dashboard card (`custom_components/vigie/frontend/landscapes/`), built from the drawing engine of the website,
// which stays their only source (vigie-web, `src/lib/scene/`).
//
//   node tools/build_card_landscapes.mjs --web ../vigie-web           writes the folder again, from that checkout (after its `npm ci`)
//   node tools/build_card_landscapes.mjs --web ../vigie-web --check   writes nothing; fails when the folder is not what it builds
//
// Four scripts (a beach, a mountain, and the worker of each) and one file of land for each drawing: a page loads its own script and the
// file of its place, nothing else. Every address is taken from the script's own, with its `?v=`, so that a browser keeps the files
// until they change. `source.json` says the commit of vigie-web and the digest of each file.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = resolve(HERE, '../custom_components/vigie/frontend/landscapes');
const args = process.argv.slice(2);
const at = args.indexOf('--web');
if (at < 0 || !args[at + 1]) {
  console.error('usage: node tools/build_card_landscapes.mjs --web <checkout of vigie-web> [--check]');
  process.exit(2);
}
const WEB = resolve(args[at + 1]);
const LIB = join(WEB, 'src', 'lib');
const { build } = await import(pathToFileURL(join(WEB, 'node_modules/vite/dist/node/index.js')).href);

const posix = (path) => path.replace(/\\/g, '/');
const I18N = posix(join(LIB, 'i18n.ts'));
/** The drawings write no word: the dictionaries of the website stay out. */
const withoutDictionaries = () => ({
  name: 'vigie-landscapes-words',
  enforce: 'pre',
  async resolveId(source, importer) {
    if (!importer || !/(^|\/)i18n(\.[jt]s)?$/.test(source)) return null;
    const found = await this.resolve(source, importer, { skipSelf: true });
    return found && posix(found.id).toLowerCase() === I18N.toLowerCase() ? join(HERE, 'card_landscapes', 'words.ts') : null;
  }
});

const made = mkdtempSync(join(tmpdir(), 'vigie-landscapes-'));
try {
  for (const page of ['beach', 'mountain'])
    await build({
      configFile: false,
      root: WEB,
      base: './',
      logLevel: 'warn',
      publicDir: false,
      resolve: { alias: { '#lib': LIB, '#scene': join(LIB, 'scene') } },
      plugins: [withoutDictionaries()],
      worker: {
        format: 'es',
        plugins: () => [withoutDictionaries()],
        rollupOptions: { output: { entryFileNames: `${page}-worker.mjs`, codeSplitting: false } }
      },
      experimental: {
        renderBuiltUrl: (file) => ({
          runtime: `new URL(${JSON.stringify(`./${file}`)} + new URL(import.meta.url).search, import.meta.url).href`
        })
      },
      build: {
        outDir: made,
        emptyOutDir: false,
        target: 'es2022',
        modulePreload: false,
        reportCompressedSize: false,
        rollupOptions: {
          input: join(HERE, 'card_landscapes', `${page}.ts`),
          preserveEntrySignatures: 'strict',
          output: {
            format: 'es',
            entryFileNames: `${page}.mjs`,
            assetFileNames: '[name][extname]',
            codeSplitting: false
          }
        }
      }
    });

  // Whose the land is goes with it.
  for (const land of ['coasts', 'data', 'kinds'])
    writeFileSync(join(made, `NOTICE-${land}.md`), readFileSync(join(WEB, 'src/lib/scene', land, 'NOTICE.md'), 'utf8').replaceAll('\r\n', '\n'));

  const files = new Map(readdirSync(made).sort().map((name) => [name, readFileSync(join(made, name))]));
  const git = (...a) => execFileSync('git', ['-C', WEB, ...a], { encoding: 'utf8' }).trim();
  const digest = (data) => createHash('sha256').update(data).digest('hex');
  const source = {
    repository: 'https://github.com/Axellum/vigie-web',
    commit: git('rev-parse', 'HEAD'),
    files: Object.fromEntries([...files].map(([name, data]) => [name, digest(data)]))
  };
  // The card asks the files at this address: a browser keeps them until one of them changes.
  const version = digest(JSON.stringify(source.files)).slice(0, 12);
  if (git('status', '--porcelain', '--', 'src/lib')) throw new Error('src/lib of vigie-web has changes that no commit holds');

  if (args.includes('--check')) {
    // The commit may be a later one: what counts is that it draws the same.
    const kept = JSON.parse(readFileSync(join(OUT, 'source.json'), 'utf8'));
    const names = [...new Set([...Object.keys(kept.files), ...files.keys()])].sort();
    const off = names.filter((name) => {
      const path = join(OUT, name);
      return !files.has(name) || !existsSync(path) || digest(readFileSync(path)) !== source.files[name];
    });
    if (off.length) {
      console.error(`Not what vigie-web ${source.commit.slice(0, 9)} builds (made from ${kept.commit.slice(0, 9)}): ${off.join(', ')}`);
      console.error('Run it again without --check, look at the drawings, and commit the folder.');
      process.exitCode = 1;
    } else console.log(`The ${files.size} files are those vigie-web ${source.commit.slice(0, 9)} builds.`);
  } else {
    mkdirSync(OUT, { recursive: true });
    for (const name of readdirSync(OUT)) if (/\.(mjs|bin)$/.test(name) && !files.has(name)) rmSync(join(OUT, name));
    for (const [name, data] of files) writeFileSync(join(OUT, basename(name)), data);
    writeFileSync(join(OUT, 'source.json'), `${JSON.stringify(source, null, 2)}\n`);
    const card = join(OUT, '..', 'vigie-card.js');
    writeFileSync(card, readFileSync(card, 'utf8').replace(/(const LANDSCAPES_VERSION = ')\w+'/, `$1${version}'`));
    const kb = (test) => Math.round([...files].filter(([name]) => test(name)).reduce((sum, [, data]) => sum + data.length, 0) / 1024);
    console.log(`${files.size} files from ${source.commit.slice(0, 9)}: ${kb((n) => n.endsWith('.mjs'))} KB of scripts, ${kb((n) => n.endsWith('.bin'))} KB of land.`);
  }
} finally {
  rmSync(made, { recursive: true, force: true });
}
