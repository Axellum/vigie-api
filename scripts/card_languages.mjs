// The languages of the dashboard card translated from its English texts (custom_components/vigie/frontend/lang/): what they lack, what
// is broken in them, and the digests the card asks their files by. docs/card-languages.md says how they work.
//
// A missing translation is an error in a language of OPEN_LANGS only: elsewhere the card says the English text. A lost {variable}, an empty text, a text held for approval,
// a character past Latin-1 and a digest that is not the one of the file are.
//
//   node scripts/card_languages.mjs                  how many texts each language lacks, and the errors (exit 1)
//   node scripts/card_languages.mjs --write          also writes the digests of the files into the card (LANG_FILES)
//   node scripts/card_languages.mjs --json out.json  every text to translate, with its French and its key
import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import vm from 'node:vm';

const FRONTEND = join(import.meta.dirname, '../custom_components/vigie/frontend');
const CARD = join(FRONTEND, 'vigie-card.js');
const LANG_FOLDER = join(FRONTEND, 'lang');
const PLACE = ' \u00a6 ';
const TABLES = ['TEXT', 'PHENOMENON', 'WMO', 'CONDITION', 'REASON', 'EDITOR_TEXT'];

// Not translated before the owner of the card approves the words: the levels of the official warnings, what limits a forecast, and what
// is said of personal data. The same rule as the website's (vigie-web, scripts/translations.mjs).
const HELD_KEYS = /rivacy|isclaimer|^(locate|settings|home)Note$|\.homeNote$|\.browserHelp$|whatKept$|^account\.delete|^level_(yellow|orange|red|green)$|^warning(_of)?$|^vigilance\.|_safety$|^(sf|aval|sarg_view)_note$/;
const HELD_TEXTS = /\{level\}|\b(does|do) not replace\b|\bnot for (navigation|safety)\b|\bpersonal data\b|\bconsent\b|\b(stays?|kept) in (your|this) browser\b|\bsent to (nobody|the site)\b|\bshown to nobody\b|\bnor a warning\b|\bnot a (current )?warning\b|\bdoes not mean there is none\b|\bthe site keeps\b|^official warning\b|\b(red|orange|yellow|green) (\w+ )?warnings?\b/i;
// The texts whose words were approved, by their English, with the digest of those words in each language.
export const APPROVED = JSON.parse(readFileSync(join(import.meta.dirname, 'card_approved_texts.json'), 'utf8'));
const digestOf = (words) => createHash('sha256').update(words).digest('hex').slice(0, 8);
const isReserved = ({ en, key }) => (key !== undefined && HELD_KEYS.test(key)) || HELD_TEXTS.test(en);
/** Reserved, and not approved: one whose English changes since is held again. */
export const isHeld = (text) => isReserved(text) && !Object.hasOwn(APPROVED, text.en);

/** The card run in a bare context, with its tables and what it does of a language. */
export function openCard(source = readFileSync(CARD, 'utf8')) {
  const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
  context.window = context;
  vm.createContext(context);
  vm.runInContext(source, context, { filename: 'vigie-card.js' });
  return vm.runInContext(`({ tables: { ${TABLES.join(', ')} }, LANG_FILES, OPEN_LANGS, agreed, COMPASS, THOUSANDS, holdWords, langOf, dayMonth, warningWords })`, context);
}

/** Every text of the card in English, with its French and its key (the name of the property it is in). */
export function cardTexts({ tables }) {
  const texts = [];
  const read = (en, fr, key) => {
    if (typeof en === 'string') {
      if (/\p{L}{2}/u.test(en.replace(/\{\w+\}|&\w+;|<[^>]+>/g, '')) && !/^[NESW]{1,2}$/.test(en)) texts.push({ en, fr, key });
    } else if (Array.isArray(en)) en.forEach((v, i) => read(v, fr?.[i], key));
    else if (en && typeof en === 'object') for (const [k, v] of Object.entries(en)) read(v, fr?.[k], k);
  };
  for (const table of Object.values(tables)) read(table.en, table.fr);
  return texts;
}

const variables = (text) => [...new Set(text.match(/\{\w+\}/g) ?? [])].sort().join(' ');
// The spaces at its ends, by which a text is joined to others.
const edges = (text) => `${/^\s*/.exec(text)[0]}|${/\s*$/.exec(text)[0]}`;
const tags = (text) => (text.match(/<[^>]+>/g) ?? []).sort().join(' ');

/** What is wrong in the words of a language: one sentence a fault. */
export function faults(words, texts, lang) {
  const held = new Set(texts.filter(isHeld).map((t) => t.en));
  const found = [];
  for (const [key, said] of Object.entries(words)) {
    const cut = key.indexOf(PLACE), place = cut < 0 ? undefined : key.slice(0, cut), english = cut < 0 ? key : key.slice(cut + PLACE.length);
    const fault = (what) => found.push(`${JSON.stringify(key)}: ${what}`);
    if (typeof said !== 'string' || !said.trim()) { fault('empty'); continue; }
    if (variables(english) !== variables(said)) fault(`its variables are "${variables(said)}", the English text has "${variables(english)}"`);
    if (tags(english) !== tags(said)) fault(`its tags are "${tags(said)}", the English text has "${tags(english)}"`);
    if (edges(english) !== edges(said)) fault('the spaces at its ends are not those of the English text');
    if (/[[\]]/.test(said.replace(/\[[^[\]|]*\|[^[\]|]*\]/g, ''))) fault('a word that goes with a count is written [one|several]');
    if (place === undefined ? held.has(english) : isHeld({ en: english, key: place })) fault('held: its words wait for approval (docs/card-languages.md)');
    const approved = lang && Object.hasOwn(APPROVED, english) && APPROVED[english][lang];
    if (approved && (place === undefined || isReserved({ en: english, key: place })) && approved !== digestOf(said)) fault(`not the words approved (docs/card-languages.md): their digest is ${digestOf(said)}`);
  }
  return found;
}

export function coverage(words, texts) {
  const asked = new Map(texts.filter((t) => !isHeld(t)).map((t) => [t.en, t]));
  const missing = [...asked.values()].filter((t) => !(t.en in words) && !(`${t.key}${PLACE}${t.en}` in words));
  const known = new Set(texts.flatMap((t) => [t.en, `${t.key}${PLACE}${t.en}`]));
  return { total: asked.size, missing, unused: Object.keys(words).filter((k) => !known.has(k)) };
}

/** What an open language lacks: the card says everything in its own words there; a hidden one may lack some. */
export const lacking = (lang, words, texts, open) =>
  open.includes(lang) ? coverage(words, texts).missing.map((t) => `${t.key}: open, and no words for ${JSON.stringify(t.en)}`) : [];

/** The languages there are: their code, their words and the digest of their file. */
export async function languages() {
  return Promise.all(readdirSync(LANG_FOLDER).filter((f) => f.endsWith('.js')).sort().map(async (file) => {
    const path = join(LANG_FOLDER, file), source = readFileSync(path);
    return { lang: file.slice(0, -3), source: source.toString('utf8'), digest: createHash('sha256').update(source).digest('hex').slice(0, 12), words: (await import(pathToFileURL(path).href)).default };
  }));
}
export const langFiles = (langs) => `const LANG_FILES = { ${langs.map(({ lang, digest }) => `${lang}: '${digest}'`).join(', ')} };`;

async function main(args) {
  const langs = await languages();
  let source = readFileSync(CARD, 'utf8'), wrong = 0;
  const line = /^const LANG_FILES = .*;$/m;
  if (args.includes('--write') && source.match(line)[0] !== langFiles(langs)) writeFileSync(CARD, (source = source.replace(line, langFiles(langs))));
  if (source.match(line)[0] !== langFiles(langs)) { wrong += 1; console.error('ERROR the digests of the card are not those of the files: node scripts/card_languages.mjs --write'); }
  const opened = openCard(source), texts = cardTexts(opened), { OPEN_LANGS } = opened;
  if (args.includes('--json')) writeFileSync(args[args.indexOf('--json') + 1], JSON.stringify({ texts: texts.filter((t) => !isHeld(t)), held: texts.filter(isHeld) }, null, 1));
  for (const { lang, words, source: file } of langs) {
    const { total, missing, unused } = coverage(words, texts), bad = faults(words, texts, lang);
    bad.push(...lacking(lang, words, texts, OPEN_LANGS));
    if (/[^\u0000-\u00ff]/.test(file)) bad.push('a character past Latin-1: write its escape (\\u2019)');
    wrong += bad.length;
    console.log(`${lang}: ${total - missing.length} of ${total} texts, ${missing.length} said in English, ${unused.length} unused`);
    for (const fault of bad) console.error(`  ERROR ${fault}`);
    if (args.includes(lang)) for (const t of missing) console.log(`  ${t.key}  ${JSON.stringify(t.en)}`);
  }
  if (wrong) process.exitCode = 1;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main(process.argv.slice(2));
