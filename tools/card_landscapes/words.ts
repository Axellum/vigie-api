// In place of the dictionaries of vigie-web (`src/lib/i18n.ts`): the drawings write no word, and the card has its own.
export type Lang = 'fr' | 'en';
export const inLang = <F, E>(lang: Lang, table: { readonly fr: F; readonly en: E }): F | E =>
  lang === 'fr' ? table.fr : table.en;
export const t = () => '';
export const translator = () => () => '';
