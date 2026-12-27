# The other languages of the dashboard card

The card is written in French and English: every text has both, in the `{ fr, en }` tables of `vigie-card.js`. German, Spanish,
Italian and Dutch are translated from the English text and are still hidden: a Home Assistant in one of them shows the card in
English, as before.

- `custom_components/vigie/frontend/lang/de.js` holds pairs, `"Light rain": "Leichter Regen"`. A text without its translation, or
  whose English changed since, is said in English: a pull request that adds a text writes French and English, and waits for nobody.
- `"<key> ¦ <English>"` translates a text at one place only, `<key>` being the name of its property in the table.
- `{names}`, tags and `&nbsp;` stay. A file holds no character past Latin-1: `\u2019` for a typographic apostrophe.
- `{n} [Tag|Tage]` gives the word that agrees with the count `{n}`.
- The dates, the decimal mark and the compass of each language are in the card (`dayMonth`, `THOUSANDS`, `COMPASS`).
- The card reads the file of a language only where Home Assistant is in it. It asks for it by the digest of its content
  (`LANG_FILES`), so a browser keeps it until it changes.

```
node scripts/card_languages.mjs                  # what each language lacks, and what is broken
node scripts/card_languages.mjs --write          # after a change of a file: its digest in the card
node scripts/card_languages.mjs de               # the texts German lacks
node scripts/card_languages.mjs --json out.json  # every text to translate
```

The levels of the official warnings, the sentences that limit what a value may be used for and what is said of personal data are
not translated before the owner of the project approves their words: the check refuses them (`HELD_KEYS`, `HELD_TEXTS`), but those of
`scripts/card_approved_texts.json`, listed by their English text with a digest of their words in each language. One whose English changes since waits again.

**To open a language**: its code in `OPEN_LANGS` of the card, and the texts of the integration in
`custom_components/vigie/translations/<code>.json`, which Home Assistant shows as soon as the file is there.
