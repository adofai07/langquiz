import {
  VERB_RANGE_MAX,
  VERSE_RANGE_MAX,
  type CorpusBookMeta,
  type CorpusManifest,
  type EnabledWordForms,
  type QuizContextItem,
  type QuizQuestion,
  type RawCorpusEntry,
  type VerbBlank,
  type VerbRange,
  type VerseRange,
  type WordFormKind,
} from '../types/quiz';
import { foldSearchText } from './dictionaryLoader';

export type NormalizedSpan = [number, number, string, WordFormKind, boolean, string?];

export interface MergedCorpusItem {
  c: number;
  vStart: number;
  vEnd: number;
  verseCount: number;
  o: string;
  t: string;
  m: NormalizedSpan[];
  /** True when the merged unit begins cleanly (not orphaned mid-sentence after a missing verse). */
  cleanStart: boolean;
}

const manifestCache = new Map<string, CorpusManifest>();
const mergedChunkCache = new Map<string, MergedCorpusItem[]>();
const glossaryCache = new Map<string, Record<string, string>>();

const SENTENCE_END_RE = /[.!?][»”"'\)\]]*\s*$/;

/**
 * Remove unmatched stray quotation marks (curly, straight, guillemets, low-high)
 * left on standalone English translations when a multi-sentence quote starts or
 * ends on another sentence.
 */
export function cleanStrayQuotes(text: string): string {
  let out = text.trim();
  if (!out) return out;

  // Balance guillemets (« ... » or inward » ... «)
  let openGuil = (out.match(/«/g) ?? []).length;
  let closeGuil = (out.match(/»/g) ?? []).length;
  while (closeGuil > openGuil && out.startsWith('»')) {
    out = out.slice(1).trimStart();
    closeGuil -= 1;
  }
  while (closeGuil > openGuil && out.endsWith('»')) {
    out = out.slice(0, -1).trimEnd();
    closeGuil -= 1;
  }
  while (openGuil > closeGuil && out.startsWith('«')) {
    out = out.slice(1).trimStart();
    openGuil -= 1;
  }
  while (openGuil > closeGuil && out.endsWith('«')) {
    out = out.slice(0, -1).trimEnd();
    openGuil -= 1;
  }

  // Balance curly double quotes (“ ... ”)
  let openCurly = (out.match(/“/g) ?? []).length;
  let closeCurly = (out.match(/”/g) ?? []).length;
  while (closeCurly > openCurly && out.endsWith('”')) {
    out = out.slice(0, -1).trimEnd();
    closeCurly -= 1;
  }
  while (openCurly > closeCurly && out.startsWith('“')) {
    out = out.slice(1).trimStart();
    openCurly -= 1;
  }
  if (openCurly === 1 && closeCurly === 0) {
    out = out.replace('“', '');
  } else if (closeCurly === 1 && openCurly === 0) {
    out = out.replace('”', '');
  }

  // Balance straight ASCII double quotes (")
  const asciiCount = (out.match(/"/g) ?? []).length;
  if (asciiCount % 2 === 1) {
    if (asciiCount >= 3 && out.startsWith('"') && !out.endsWith('"')) {
      out = `${out}"`;
    } else if (out.endsWith('"')) {
      out = out.slice(0, -1).trimEnd();
    } else if (out.startsWith('"')) {
      out = out.slice(1).trimStart();
    } else if (asciiCount === 1) {
      out = out.replace('"', '');
    }
  }

  return out;
}

/**
 * Strip unmatched outer quotation marks (e.g. Spanish RAE continuation "»",
 * split multi-sentence « / », or unmatched „ / “ / ” / ") from a standalone
 * original sentence while shifting every span's [start, end] offsets cleanly.
 */
export function cleanOriginalStrayQuotes(
  original: string,
  spans: NormalizedSpan[]
): { original: string; spans: NormalizedSpan[] } {
  let text = original;
  let curSpans = spans.map((sp) => [...sp] as NormalizedSpan);

  const removeAt = (pos: number, count = 1): boolean => {
    if (pos < 0 || pos + count > text.length) return false;
    // Never slice into an annotated word span
    for (const [s, e] of curSpans) {
      if (pos < e && pos + count > s) return false;
    }
    text = text.slice(0, pos) + text.slice(pos + count);
    curSpans = curSpans.map(([s, e, l, k, b, c]) => [
      s > pos ? s - count : s,
      e > pos ? e - count : e,
      l,
      k,
      b,
      c,
    ]);
    return true;
  };

  const stripLeading = (ch: string) => {
    if (text.startsWith(ch) && removeAt(0, 1)) {
      while (text.startsWith(' ') && removeAt(0, 1)) {
        // strip stray space immediately following removed opening quote
      }
      return true;
    }
    // Also handle dialogue dash + stray opening quote: "— «Text" or "— »Text"
    const dashPrefix = /^(?:—|–|-)\s*/.exec(text);
    if (dashPrefix && text[dashPrefix[0].length] === ch) {
      const idx = dashPrefix[0].length;
      if (removeAt(idx, 1)) {
        return true;
      }
    }
    return false;
  };

  const stripTrailing = (ch: string) => {
    if (text.endsWith(ch) && removeAt(text.length - 1, 1)) {
      while (text.endsWith(' ') && removeAt(text.length - 1, 1)) {
        // strip trailing whitespace left behind
      }
      return true;
    }
    return false;
  };

  // 1. Guillemets (« and » — handles both Spanish «...» / continuation » and German/Czech »...«)
  let cLeft = (text.match(/«/g) ?? []).length;
  let cRight = (text.match(/»/g) ?? []).length;
  while (cRight > cLeft) {
    if (stripLeading('»') || stripTrailing('»')) {
      cRight -= 1;
    } else {
      break;
    }
  }
  while (cLeft > cRight) {
    if (stripLeading('«') || stripTrailing('«')) {
      cLeft -= 1;
    } else {
      break;
    }
  }

  // 2. Low-high quotes („ paired with “ or ”) and curly quotes (“ ... ”)
  let cLow = (text.match(/„/g) ?? []).length;
  let cOpenCurly = (text.match(/“/g) ?? []).length;
  let cCloseCurly = (text.match(/”/g) ?? []).length;
  const highCount = cOpenCurly + cCloseCurly;
  if (cLow > highCount) {
    while (cLow > highCount && stripLeading('„')) {
      cLow -= 1;
    }
  } else if (cLow === 0) {
    while (cCloseCurly > cOpenCurly && stripTrailing('”')) {
      cCloseCurly -= 1;
    }
    while (cOpenCurly > cCloseCurly && (stripLeading('“') || stripTrailing('“'))) {
      cOpenCurly -= 1;
    }
  } else if (cLow < highCount) {
    // Low quote present but extra closing high quote at end
    let extra = highCount - cLow;
    while (extra > 0 && (stripTrailing('“') || stripTrailing('”'))) {
      extra -= 1;
    }
  }

  // 3. Straight ASCII double quotes (")
  const asciiCount = (text.match(/"/g) ?? []).length;
  if (asciiCount === 1) {
    if (!stripLeading('"')) {
      stripTrailing('"');
    }
  }

  return { original: text, spans: curSpans };
}

function startsWithLowercase(text: string): boolean {
  const trimmed = text.trimStart();
  if (!trimmed) return false;
  const first = trimmed[0];
  return first !== first.toUpperCase() && first === first.toLowerCase();
}

/**
 * Merge consecutive verses within a chapter that belong to the same grammatical
 * sentence (when the previous verse does not end with terminal `.!?` punctuation
 * or the next verse starts with a lowercase letter).
 */
export function mergeSplitVerses(entries: RawCorpusEntry[]): MergedCorpusItem[] {
  const merged: MergedCorpusItem[] = [];

  for (const entry of entries) {
    const prev = merged[merged.length - 1];
    const isAdjacent = prev && prev.c === entry.c && entry.v === prev.vEnd + 1;
    const shouldMerge =
      isAdjacent && (!SENTENCE_END_RE.test(prev.o) || startsWithLowercase(entry.o));

    if (shouldMerge && prev) {
      const offset = prev.o.length + 1;
      prev.o = `${prev.o} ${entry.o}`;
      prev.t = prev.t && entry.t ? `${prev.t} ${entry.t}` : prev.t || entry.t;
      for (const [start, end, lemma, kind, isBase, cue] of entry.m) {
        prev.m.push([start + offset, end + offset, lemma, kind ?? 'v', Boolean(isBase), cue]);
      }
      prev.vEnd = entry.v;
      prev.verseCount += 1;
    } else {
      merged.push({
        c: entry.c,
        vStart: entry.v,
        vEnd: entry.v,
        verseCount: 1,
        o: entry.o,
        t: entry.t,
        m: entry.m.map(([s, e, l, k, b, c]) => [s, e, l, k ?? 'v', Boolean(b), c]),
        cleanStart: !startsWithLowercase(entry.o),
      });
    }
  }

  return merged;
}

function baseDir(manifestUrl: string): string {
  const idx = manifestUrl.lastIndexOf('/');
  return idx >= 0 ? manifestUrl.slice(0, idx + 1) : '/';
}

export async function loadCorpusManifest(manifestUrl: string): Promise<CorpusManifest> {
  const existing = manifestCache.get(manifestUrl);
  if (existing) return existing;

  const res = await fetch(manifestUrl);
  if (!res.ok) {
    throw new Error(`Failed to load corpus manifest (${res.status})`);
  }
  const data = (await res.json()) as CorpusManifest;
  manifestCache.set(manifestUrl, data);
  return data;
}

export async function loadCorpusGlossary(manifestUrl: string): Promise<Record<string, string>> {
  const url = `${baseDir(manifestUrl)}glossary.json`;
  const existing = glossaryCache.get(url);
  if (existing) return existing;

  try {
    const res = await fetch(url);
    if (!res.ok) {
      return {};
    }
    const data = (await res.json()) as Record<string, string>;
    if (data && typeof data === 'object') {
      glossaryCache.set(url, data);
      return data;
    }
    return {};
  } catch {
    return {};
  }
}

export async function loadBookMergedItems(
  manifestUrl: string,
  book: CorpusBookMeta
): Promise<MergedCorpusItem[]> {
  const url = `${baseDir(manifestUrl)}${book.chunkFile}`;
  const existing = mergedChunkCache.get(url);
  if (existing) return existing;

  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`Failed to load corpus chunk ${book.id} (${res.status})`);
  }
  const entries = (await res.json()) as RawCorpusEntry[];
  const merged = mergeSplitVerses(entries);
  mergedChunkCache.set(url, merged);
  return merged;
}

export function filterSpansByForms(
  spans: NormalizedSpan[],
  wordForms: EnabledWordForms,
  includeBaseForms = false
): NormalizedSpan[] {
  return spans.filter(([, , , kind, isBase]) => {
    if (!wordForms[kind]) return false;
    if (!includeBaseForms && isBase) return false;
    return true;
  });
}

const ALL_FORM_KINDS: WordFormKind[] = ['v', 'p', 'g', 't', 'd', 'n', 'a', 'r'];

export function buildContextItems(
  items: MergedCorpusItem[],
  chosenIndex: number,
  prevCount = 2,
  nextCount = 1
): QuizContextItem[] {
  const chosen = items[chosenIndex];
  if (!chosen) return [];
  const context: QuizContextItem[] = [];

  for (let offset = prevCount; offset >= 1; offset -= 1) {
    const neighbor = items[chosenIndex - offset];
    if (neighbor && neighbor.c === chosen.c) {
      context.push({
        position: 'prev',
        chapter: neighbor.c,
        verse: neighbor.vStart,
        verseEnd: neighbor.vEnd,
        original: cleanOriginalStrayQuotes(neighbor.o, []).original,
        translation: cleanStrayQuotes(neighbor.t),
      });
    }
  }

  for (let offset = 1; offset <= nextCount; offset += 1) {
    const neighbor = items[chosenIndex + offset];
    if (neighbor && neighbor.c === chosen.c) {
      context.push({
        position: 'next',
        chapter: neighbor.c,
        verse: neighbor.vStart,
        verseEnd: neighbor.vEnd,
        original: cleanOriginalStrayQuotes(neighbor.o, []).original,
        translation: cleanStrayQuotes(neighbor.t),
      });
    }
  }

  return context;
}

export function toQuizQuestion(
  manifest: CorpusManifest,
  book: CorpusBookMeta,
  item: MergedCorpusItem,
  wordForms: EnabledWordForms,
  includeBaseForms = false,
  context?: QuizContextItem[]
): QuizQuestion {
  const cleaned = cleanOriginalStrayQuotes(item.o, item.m);
  const activeSpans = filterSpansByForms(cleaned.spans, wordForms, includeBaseForms);
  // If an explicitly loaded deep-link has 0 spans in the selected categories, fall back to inflected spans (or all spans)
  const fallbackSpans = includeBaseForms
    ? cleaned.spans
    : cleaned.spans.filter(([, , , , isBase]) => !isBase);
  const chosenSpans =
    activeSpans.length > 0 ? activeSpans : fallbackSpans.length > 0 ? fallbackSpans : cleaned.spans;

  const blanks: VerbBlank[] = chosenSpans.map(([start, end, lemma, kind, isBase, cue], index) => ({
    index,
    start,
    end,
    answer: cleaned.original.slice(start, end),
    lemma,
    kind,
    isBase,
    ...(cue ? { cue } : {}),
  }));

  const bookNativeName = book.nativeName ?? book.plName ?? book.enName;
  const verseLabel =
    item.vStart === item.vEnd ? `${item.c}:${item.vStart}` : `${item.c}:${item.vStart}–${item.vEnd}`;
  const formsKey =
    ALL_FORM_KINDS.filter((k) => wordForms[k]).join('') + (includeBaseForms ? '+b' : '');

  return {
    id: `${manifest.id}:${book.id}:${item.c}:${item.vStart}-${item.vEnd}:${formsKey}`,
    bookIndex: book.index,
    bookId: book.id,
    bookNativeName,
    bookEnName: book.enName,
    chapter: item.c,
    verse: item.vStart,
    verseEnd: item.vEnd,
    verseCount: item.verseCount,
    reference: `${bookNativeName} (${book.enName}) ${verseLabel}`,
    original: cleaned.original,
    translation: cleanStrayQuotes(item.t),
    translationSource: manifest.translationSource,
    blanks,
    ...(context && context.length > 0 ? { context } : {}),
  };
}

export function matchesVerbRange(blankCount: number, range: VerbRange): boolean {
  if (blankCount <= 0) return false;
  if (blankCount < range.min) return false;
  if (range.max < VERB_RANGE_MAX && blankCount > range.max) return false;
  return true;
}

export function matchesVerseRange(verseCount: number, range: VerseRange): boolean {
  if (verseCount <= 0) return false;
  if (verseCount < range.min) return false;
  if (range.max < VERSE_RANGE_MAX && verseCount > range.max) return false;
  return true;
}

function matchesFilters(
  item: MergedCorpusItem,
  wordForms: EnabledWordForms,
  includeBaseForms: boolean,
  verbRange: VerbRange,
  verseRange: VerseRange
): boolean {
  const count = filterSpansByForms(item.m, wordForms, includeBaseForms).length;
  return (
    item.cleanStart &&
    matchesVerbRange(count, verbRange) &&
    matchesVerseRange(item.verseCount, verseRange)
  );
}

function pickWeightedBook(books: CorpusBookMeta[]): CorpusBookMeta {
  const eligible = books.filter((b) => b.verseCount > 0);
  const totalWeight = eligible.reduce((sum, b) => sum + b.verseCount, 0);
  let r = Math.random() * totalWeight;
  for (const book of eligible) {
    r -= book.verseCount;
    if (r <= 0) return book;
  }
  return eligible[eligible.length - 1];
}

export async function pickRandomQuestion(
  manifestUrl: string,
  wordForms: EnabledWordForms,
  includeBaseForms: boolean,
  verbRange: VerbRange,
  verseRange: VerseRange,
  recentIds: Set<string>
): Promise<QuizQuestion> {
  const manifest = await loadCorpusManifest(manifestUrl);
  const triedBooks = new Set<string>();

  for (let attempt = 0; attempt < 18; attempt++) {
    const book = pickWeightedBook(manifest.books);
    triedBooks.add(book.id);
    const items = await loadBookMergedItems(manifestUrl, book);
    const matching = items.filter((it) =>
      matchesFilters(it, wordForms, includeBaseForms, verbRange, verseRange)
    );
    if (matching.length === 0) continue;

    const fresh = matching.filter(
      (it) => !recentIds.has(`${manifest.id}:${book.id}:${it.c}:${it.vStart}-${it.vEnd}`)
    );
    const pool = fresh.length > 0 ? fresh : matching;
    const chosen = pool[Math.floor(Math.random() * pool.length)];
    const chosenIdx = items.indexOf(chosen);
    return toQuizQuestion(
      manifest,
      book,
      chosen,
      wordForms,
      includeBaseForms,
      buildContextItems(items, chosenIdx)
    );
  }

  for (const book of manifest.books) {
    if (triedBooks.has(book.id)) continue;
    const items = await loadBookMergedItems(manifestUrl, book);
    const matching = items.filter((it) =>
      matchesFilters(it, wordForms, includeBaseForms, verbRange, verseRange)
    );
    if (matching.length > 0) {
      const chosen = matching[Math.floor(Math.random() * matching.length)];
      const chosenIdx = items.indexOf(chosen);
      return toQuizQuestion(
        manifest,
        book,
        chosen,
        wordForms,
        includeBaseForms,
        buildContextItems(items, chosenIdx)
      );
    }
  }

  for (const book of manifest.books) {
    const items = await loadBookMergedItems(manifestUrl, book);
    const matching = items.filter(
      (it) => filterSpansByForms(it.m, wordForms, includeBaseForms).length > 0
    );
    if (matching.length > 0) {
      const chosen = matching[Math.floor(Math.random() * matching.length)];
      const chosenIdx = items.indexOf(chosen);
      return toQuizQuestion(
        manifest,
        book,
        chosen,
        wordForms,
        includeBaseForms,
        buildContextItems(items, chosenIdx)
      );
    }
  }

  const firstBook = manifest.books[0];
  const items = await loadBookMergedItems(manifestUrl, firstBook);
  return toQuizQuestion(
    manifest,
    firstBook,
    items[0],
    wordForms,
    includeBaseForms,
    buildContextItems(items, 0)
  );
}

export function clearCorpusCache(): void {
  manifestCache.clear();
  mergedChunkCache.clear();
  glossaryCache.clear();
}

export async function loadSpecificQuestion(
  manifestUrl: string,
  bookId: string,
  chapter: number,
  verse: number,
  wordForms: EnabledWordForms,
  includeBaseForms = false
): Promise<QuizQuestion | null> {
  const manifest = await loadCorpusManifest(manifestUrl);
  const book = manifest.books.find((b) => b.id === bookId);
  if (!book) return null;

  const items = await loadBookMergedItems(manifestUrl, book);
  const foundIdx = items.findIndex((it) => it.c === chapter && it.vStart <= verse && verse <= it.vEnd);
  if (foundIdx === -1) return null;

  return toQuizQuestion(
    manifest,
    book,
    items[foundIdx],
    wordForms,
    includeBaseForms,
    buildContextItems(items, foundIdx)
  );
}

// ─── Verse / Passage Reference Parser & Corpus Search ───────────────────────

/** Common English and multilingual Bible book abbreviations mapped to canonical manifest book IDs. */
const BIBLE_BOOK_ALIASES: Record<string, string> = {
  gen: 'gn',
  ge: 'gn',
  rdz: 'gn',
  moj: 'gn',
  '1mose': 'gn',
  '1mojz': 'gn',
  '1mojzisova': 'gn',
  exod: 'ex',
  wyj: 'ex',
  '2mose': 'ex',
  '2mojz': 'ex',
  lev: 'lv',
  kpl: 'lv',
  '3mose': 'lv',
  '3mojz': 'lv',
  num: 'nm',
  lb: 'nm',
  '4mose': 'nm',
  '4mojz': 'nm',
  deut: 'dt',
  pwt: 'dt',
  '5mose': 'dt',
  '5mojz': 'dt',
  josh: 'js',
  jos: 'js',
  joz: 'js',
  judg: 'jz',
  jdg: 'jz',
  sdz: 'jz',
  ruth: 'rt',
  rut: 'rt',
  '1sam': '1sm',
  '1sa': '1sm',
  '1s': '1sm',
  '2sam': '2sm',
  '2sa': '2sm',
  '2s': '2sm',
  '1kgs': '1rs',
  '1ki': '1rs',
  '1k': '1rs',
  '1kings': '1rs',
  '1krl': '1rs',
  '1kon': '1rs',
  '2kgs': '2rs',
  '2ki': '2rs',
  '2k': '2rs',
  '2kings': '2rs',
  '2krl': '2rs',
  '2kon': '2rs',
  '1chr': '1cr',
  '1ch': '1cr',
  '1krn': '1cr',
  '2chr': '2cr',
  '2ch': '2cr',
  '2krn': '2cr',
  ezr: 'ed',
  ezra: 'ed',
  ezd: 'ed',
  neh: 'ne',
  est: 'et',
  esth: 'et',
  hiob: 'job',
  hi: 'job',
  ps: 'sl',
  psa: 'sl',
  psalm: 'sl',
  psalms: 'sl',
  psalmy: 'sl',
  psalmen: 'sl',
  psaumes: 'sl',
  psalmi: 'sl',
  salmos: 'sl',
  sal: 'sl',
  zalmy: 'sl',
  z: 'sl',
  pr: 'pv',
  pro: 'pv',
  prov: 'pv',
  proverbs: 'pv',
  prz: 'pv',
  spr: 'pv',
  ecc: 'ec',
  eccl: 'ec',
  koh: 'ec',
  kaz: 'ec',
  song: 'ct',
  sos: 'ct',
  cant: 'ct',
  pnp: 'ct',
  isa: 'is',
  jes: 'is',
  iz: 'is',
  jer: 'jr',
  lam: 'lm',
  ezek: 'ez',
  eze: 'ez',
  hes: 'ez',
  dan: 'dn',
  hos: 'os',
  oz: 'os',
  joel: 'jl',
  amos: 'am',
  obad: 'ob',
  oba: 'ob',
  jon: 'jn',
  jonah: 'jn',
  jonasz: 'jn',
  jona: 'jn',
  mic: 'mq',
  mi: 'mq',
  nah: 'na',
  hab: 'hc',
  zeph: 'sf',
  zep: 'sf',
  zef: 'sf',
  hag: 'ag',
  zech: 'zc',
  zec: 'zc',
  sach: 'zc',
  mal: 'ml',
  mat: 'mt',
  matt: 'mt',
  mk: 'mc',
  mrk: 'mc',
  mark: 'mc',
  mar: 'mc',
  lk: 'lc',
  luk: 'lc',
  luke: 'lc',
  luc: 'lc',
  jn: 'jo',
  jhn: 'jo',
  joh: 'jo',
  john: 'jo',
  jan: 'jo',
  juan: 'jo',
  jean: 'jo',
  ivan: 'jo',
  jovan: 'jo',
  act: 'atos',
  acts: 'atos',
  dz: 'atos',
  apg: 'atos',
  sk: 'atos',
  rom: 'rm',
  ro: 'rm',
  rz: 'rm',
  rim: 'rm',
  '1cor': '1co',
  '1kor': '1co',
  '2cor': '2co',
  '2kor': '2co',
  gal: 'gl',
  eph: 'ef',
  phil: 'fp',
  php: 'fp',
  flp: 'fp',
  fil: 'fp',
  col: 'cl',
  kol: 'cl',
  '1thess': '1ts',
  '1th': '1ts',
  '1tes': '1ts',
  '2thess': '2ts',
  '2th': '2ts',
  '2tes': '2ts',
  '1tim': '1tm',
  '1ti': '1tm',
  '2tim': '2tm',
  '2ti': '2tm',
  tit: 'tt',
  phlm: 'fm',
  phm: 'fm',
  flm: 'fm',
  heb: 'hb',
  hbr: 'hb',
  hebr: 'hb',
  jas: 'tg',
  jam: 'tg',
  jak: 'tg',
  james: 'tg',
  sant: 'tg',
  jacq: 'tg',
  '1pet': '1pe',
  '1pt': '1pe',
  '1p': '1pe',
  '2pet': '2pe',
  '2pt': '2pe',
  '2p': '2pe',
  '1jn': '1jo',
  '1john': '1jo',
  '1jhn': '1jo',
  '1j': '1jo',
  '2jn': '2jo',
  '2john': '2jo',
  '2jhn': '2jo',
  '2j': '2jo',
  '3jn': '3jo',
  '3john': '3jo',
  '3jhn': '3jo',
  '3j': '3jo',
  jude: 'jd',
  jud: 'jd',
  rev: 'ap',
  re: 'ap',
  apoc: 'ap',
  offb: 'ap',
  obj: 'ap',
  zj: 'ap',
  otk: 'ap',
};

export interface ParsedReference {
  book: CorpusBookMeta;
  chapter?: number;
  verse?: number;
}

export interface CorpusSearchHit {
  book: CorpusBookMeta;
  chapter: number;
  verse: number;
  verseEnd: number;
  original: string;
  translation: string;
  blankCount: number;
  matchField: 'ref' | 'original' | 'translation' | 'lemma';
}

function normalizeBookToken(raw: string): string {
  return foldSearchText(raw)
    .replace(/\./g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function stripCommonBookPrefix(norm: string): string {
  return norm
    .replace(/^(?:ksiega|kniha|ewangelia|evangelium|evangelij|list|poslanica|buch|livre|libro)\s+/, '')
    .trim();
}

export function matchBookInManifest(
  rawBook: string,
  books: CorpusBookMeta[]
): CorpusBookMeta | null {
  const norm = normalizeBookToken(rawBook);
  if (!norm) return null;
  const compact = norm.replace(/\s+/g, '');

  // 1. Exact native / English name match first (so "jonah" matches Jonah, "john" matches John)
  for (const b of books) {
    const enNorm = normalizeBookToken(b.enName);
    const natNorm = normalizeBookToken(b.nativeName ?? b.plName ?? '');
    if (norm === enNorm || norm === natNorm || norm === stripCommonBookPrefix(natNorm)) {
      return b;
    }
  }

  // 2. Standard multilingual Bible abbreviations (e.g. "jn" -> John, "ps" -> Psalms, "1 cor" -> 1co)
  const aliasId = BIBLE_BOOK_ALIASES[compact] ?? BIBLE_BOOK_ALIASES[norm];
  if (aliasId) {
    const byAlias = books.find((b) => b.id === aliasId);
    if (byAlias) return byAlias;
  }

  // 3. Direct manifest book ID match (e.g. "gn", "sl", "ch3")
  const byId = books.find((b) => b.id.toLowerCase() === compact);
  if (byId) return byId;

  // 4. Generic chapter selector for literature corpora ("ch 3", "chapter 3", "kapitel 3", "rozdzial 3")
  const chMatch = /^(?:ch|chap|chapter|kap|kapitel|rozdzial|kapitola|capitulo|chapitre|poglavlje)\s*(\d+)$/.exec(
    norm
  );
  if (chMatch) {
    const chNum = Number(chMatch[1]);
    const byChId = books.find((b) => b.id.toLowerCase() === `ch${chNum}`);
    if (byChId) return byChId;
    if (chNum >= 1 && chNum <= books.length) {
      return books[chNum - 1];
    }
  }

  // 5. Prefix match on English or native book name (requires >= 2 chars)
  if (norm.length >= 2) {
    for (const b of books) {
      const enNorm = normalizeBookToken(b.enName);
      const natNorm = normalizeBookToken(b.nativeName ?? b.plName ?? '');
      const natShort = stripCommonBookPrefix(natNorm);
      if (
        enNorm.startsWith(norm) ||
        natNorm.startsWith(norm) ||
        (natShort && natShort.startsWith(norm))
      ) {
        return b;
      }
      // Match after "Title · Subtitle" separator in novel chapter titles
      const dotParts = natNorm.split('·').map((p) => p.trim());
      if (dotParts.length > 1 && dotParts[dotParts.length - 1].startsWith(norm)) {
        return b;
      }
    }
  }

  return null;
}

/**
 * Parse a user-typed reference like "Gen 3:13", "John 3:16", "Ps 23", "1 Cor 13 4",
 * "ch3:12", "3:13", or "15" against the active corpus's book list.
 */
export function parseReferenceQuery(
  rawQuery: string,
  books: CorpusBookMeta[],
  currentBookId?: string,
  isSentenceCorpus = false
): ParsedReference | null {
  const q = rawQuery.trim();
  if (!q || books.length === 0) return null;

  const currentBook = books.find((b) => b.id === currentBookId) ?? books[0];

  // A. Pure numeric chapter:verse (e.g. "3:13", "3.13", "3 13")
  const numPair = /^(\d{1,3})\s*[:.\s-]\s*(\d{1,4})$/.exec(q);
  if (numPair) {
    const n1 = Number(numPair[1]);
    const n2 = Number(numPair[2]);
    if (isSentenceCorpus) {
      const targetBook = books.find((b) => b.id === `ch${n1}`) ?? books[n1 - 1];
      if (targetBook) {
        return { book: targetBook, chapter: n1, verse: n2 };
      }
    }
    return { book: currentBook, chapter: n1, verse: n2 };
  }

  // B. Single integer (e.g. "13"): verse/sentence in current chapter for sentence corpora, or chapter in Bible
  const singleNum = /^(\d{1,4})$/.exec(q);
  if (singleNum) {
    const n = Number(singleNum[1]);
    if (isSentenceCorpus) {
      return { book: currentBook, chapter: currentBook.index + 1, verse: n };
    }
    return { book: currentBook, chapter: n };
  }

  // B2. Literature chapter + sentence form ("ch 3:12", "chapter 3:12", "Chapter 3 12")
  const chapWordPair =
    /^(?:ch|chap|chapter|kap|kapitel|rozdzial|kapitola|capitulo|chapitre|poglavlje)\s*(\d{1,3})\s*[:.,\s-]\s*(\d{1,4})$/i.exec(
      foldSearchText(q)
    );
  if (chapWordPair) {
    const chNum = Number(chapWordPair[1]);
    const vNum = Number(chapWordPair[2]);
    const matched =
      books.find((b) => b.id.toLowerCase() === `ch${chNum}`) ??
      (chNum >= 1 && chNum <= books.length ? books[chNum - 1] : undefined);
    if (matched) {
      return { book: matched, chapter: chNum, verse: vNum };
    }
  }

  // C. "<book> <chapter>:<verse>" or "<book> <chapter> <verse>" or "<book>-<chapter>-<verse>"
  const bookChapVerse = /^(.+?)\s*[\s-]\s*(\d{1,3})\s*[:.,\s-]\s*(\d{1,4})$/.exec(q);
  if (bookChapVerse) {
    const matched = matchBookInManifest(bookChapVerse[1], books);
    if (matched) {
      return {
        book: matched,
        chapter: Number(bookChapVerse[2]),
        verse: Number(bookChapVerse[3]),
      };
    }
  }

  // D. Compact novel ref "ch3:12" (no space before colon)
  const compactColon = /^([a-z0-9]+)\s*:\s*(\d{1,4})$/i.exec(q);
  if (compactColon) {
    const matched = matchBookInManifest(compactColon[1], books);
    if (matched) {
      return {
        book: matched,
        chapter: matched.index + 1,
        verse: Number(compactColon[2]),
      };
    }
  }

  // E. "<book> <number>" (e.g. "Psalm 23", "Gen 3", "ch3 12")
  const bookSingleNum = /^(.+?)\s+(\d{1,4})$/.exec(q);
  if (bookSingleNum) {
    const matched = matchBookInManifest(bookSingleNum[1], books);
    if (matched) {
      const n = Number(bookSingleNum[2]);
      if (isSentenceCorpus) {
        return { book: matched, chapter: matched.index + 1, verse: n };
      }
      return { book: matched, chapter: n };
    }
  }

  // F. Exact book name / chapter label alone (e.g. "Psalms", "Chapter 5")
  const bookOnly = matchBookInManifest(q, books);
  if (bookOnly) {
    // Only treat as a book-only reference if it's a strong exact/alias/chapter match (not accidental substring of a common search word)
    const norm = normalizeBookToken(q);
    const compact = norm.replace(/\s+/g, '');
    const enNorm = normalizeBookToken(bookOnly.enName);
    const natNorm = normalizeBookToken(bookOnly.nativeName ?? bookOnly.plName ?? '');
    const isStrongBookMatch =
      norm === enNorm ||
      norm === natNorm ||
      norm === stripCommonBookPrefix(natNorm) ||
      Boolean(BIBLE_BOOK_ALIASES[compact]) ||
      /^(?:ch|chap|chapter|kap|kapitel|rozdzial|kapitola|capitulo|chapitre|poglavlje)\s*\d+$/.test(
        norm
      );
    if (isStrongBookMatch) {
      return { book: bookOnly };
    }
  }

  return null;
}

/** Extract clean, human-readable chapter list from a loaded book's merged items. */
export function getBookChapters(items: MergedCorpusItem[]): number[] {
  const seen = new Set<number>();
  for (const it of items) {
    seen.add(it.c);
  }
  return Array.from(seen).sort((a, b) => a - b);
}

/** Build a compact display label for a book / chapter option inside a selector. */
export function formatBookSelectorLabel(
  book: CorpusBookMeta,
  isSentenceCorpus: boolean
): string {
  const num = String(book.index + 1).padStart(2, '0');
  const native = book.nativeName ?? book.plName ?? book.enName;
  if (isSentenceCorpus) {
    const parts = native.split('·').map((p) => p.trim());
    const sectionName = parts.length > 1 ? parts.slice(1).join(' · ') : native;
    return `${num} · ${sectionName}`;
  }
  if (native.toLowerCase() === book.enName.toLowerCase()) {
    return `${num} · ${native}`;
  }
  return `${num} · ${native} (${book.enName})`;
}

export interface SearchCorpusOptions {
  manifestUrl: string;
  query: string;
  scope: 'book' | 'corpus';
  currentBookId?: string;
  wordForms: EnabledWordForms;
  includeBaseForms: boolean;
  maxResults?: number;
  signal?: AbortSignal;
  onProgress?: (hits: CorpusSearchHit[], scannedBooks: number, totalBooks: number) => void;
}

export interface SearchCorpusResult {
  hits: CorpusSearchHit[];
  parsedRef: ParsedReference | null;
  truncated: boolean;
  scannedBooks: number;
  totalBooks: number;
}

function itemToSearchHit(
  book: CorpusBookMeta,
  item: MergedCorpusItem,
  wordForms: EnabledWordForms,
  includeBaseForms: boolean,
  matchField: CorpusSearchHit['matchField']
): CorpusSearchHit {
  const cleaned = cleanOriginalStrayQuotes(item.o, item.m);
  const blankCount = filterSpansByForms(cleaned.spans, wordForms, includeBaseForms).length;
  return {
    book,
    chapter: item.c,
    verse: item.vStart,
    verseEnd: item.vEnd,
    original: cleaned.original,
    translation: cleanStrayQuotes(item.t),
    blankCount,
    matchField,
  };
}

/**
 * Search a corpus by reference (e.g. "Gen 3:13", "Ps 23", "3:13") or by text / English translation / lemma.
 * Streams hits cleanly in small parallel batches and aborts immediately when `signal` fires.
 */
export async function searchCorpusItems(options: SearchCorpusOptions): Promise<SearchCorpusResult> {
  const {
    manifestUrl,
    query,
    scope,
    currentBookId,
    wordForms,
    includeBaseForms,
    maxResults = 60,
    signal,
    onProgress,
  } = options;

  const manifest = await loadCorpusManifest(manifestUrl);
  const isSentenceCorpus = manifest.unit === 'sentence';
  const trimmed = query.trim();

  if (!trimmed) {
    return { hits: [], parsedRef: null, truncated: false, scannedBooks: 0, totalBooks: manifest.books.length };
  }

  // 1. Check reference match first (instant — loads at most 1 book chunk)
  const parsedRef = parseReferenceQuery(trimmed, manifest.books, currentBookId, isSentenceCorpus);
  if (parsedRef) {
    const items = await loadBookMergedItems(manifestUrl, parsedRef.book);
    if (signal?.aborted) {
      return { hits: [], parsedRef, truncated: false, scannedBooks: 1, totalBooks: 1 };
    }
    const refHits: CorpusSearchHit[] = [];

    if (parsedRef.chapter !== undefined && parsedRef.verse !== undefined) {
      const exact = items.find(
        (it) =>
          it.c === parsedRef.chapter &&
          it.vStart <= parsedRef.verse! &&
          parsedRef.verse! <= it.vEnd
      );
      if (exact) {
        refHits.push(itemToSearchHit(parsedRef.book, exact, wordForms, includeBaseForms, 'ref'));
      } else {
        // Fallback: if single-chapter sentence book where `c` differs from `book.index + 1`
        const byVerseOnly = isSentenceCorpus
          ? items.find((it) => it.vStart <= parsedRef.verse! && parsedRef.verse! <= it.vEnd)
          : undefined;
        if (byVerseOnly) {
          refHits.push(
            itemToSearchHit(parsedRef.book, byVerseOnly, wordForms, includeBaseForms, 'ref')
          );
        }
      }
    } else if (parsedRef.chapter !== undefined) {
      const chItems = items.filter((it) => it.c === parsedRef.chapter);
      for (const it of chItems.slice(0, maxResults)) {
        refHits.push(itemToSearchHit(parsedRef.book, it, wordForms, includeBaseForms, 'ref'));
      }
      return {
        hits: refHits,
        parsedRef,
        truncated: chItems.length > maxResults,
        scannedBooks: 1,
        totalBooks: 1,
      };
    } else {
      // Book-only reference: show opening verses of chapter 1 (or first chapter)
      const firstCh = items[0]?.c;
      const chItems = firstCh !== undefined ? items.filter((it) => it.c === firstCh) : items;
      for (const it of chItems.slice(0, maxResults)) {
        refHits.push(itemToSearchHit(parsedRef.book, it, wordForms, includeBaseForms, 'ref'));
      }
      return {
        hits: refHits,
        parsedRef,
        truncated: chItems.length > maxResults,
        scannedBooks: 1,
        totalBooks: 1,
      };
    }

    if (refHits.length > 0) {
      return {
        hits: refHits,
        parsedRef,
        truncated: false,
        scannedBooks: 1,
        totalBooks: 1,
      };
    }
  }

  // 2. Text / translation / lemma search (requires >= 2 chars)
  const foldedQuery = foldSearchText(trimmed);
  const lowerQuery = trimmed.toLowerCase();
  if (foldedQuery.length < 2) {
    return {
      hits: [],
      parsedRef,
      truncated: false,
      scannedBooks: 0,
      totalBooks: manifest.books.length,
    };
  }

  let targetBooks: CorpusBookMeta[];
  if (scope === 'book') {
    const cur = manifest.books.find((b) => b.id === currentBookId) ?? manifest.books[0];
    targetBooks = cur ? [cur] : [];
  } else {
    // Search current book first for immediate hits, then remaining books in canonical order
    const cur = manifest.books.find((b) => b.id === currentBookId);
    targetBooks = cur
      ? [cur, ...manifest.books.filter((b) => b.id !== cur.id)]
      : [...manifest.books];
  }

  const hits: CorpusSearchHit[] = [];
  let truncated = false;
  let scanned = 0;
  const totalBooks = targetBooks.length;
  const BATCH_SIZE = 6;

  for (let i = 0; i < targetBooks.length; i += BATCH_SIZE) {
    if (signal?.aborted) break;
    const batch = targetBooks.slice(i, i + BATCH_SIZE);
    const loadedBatch = await Promise.all(
      batch.map(async (book) => ({
        book,
        items: await loadBookMergedItems(manifestUrl, book),
      }))
    );
    if (signal?.aborted) break;

    for (const { book, items } of loadedBatch) {
      scanned += 1;
      for (const it of items) {
        let matchField: CorpusSearchHit['matchField'] | null = null;
        if (foldSearchText(it.o).includes(foldedQuery)) {
          matchField = 'original';
        } else if (it.t.toLowerCase().includes(lowerQuery)) {
          matchField = 'translation';
        } else if (it.m.some((sp) => foldSearchText(sp[2]) === foldedQuery)) {
          matchField = 'lemma';
        }

        if (matchField) {
          hits.push(itemToSearchHit(book, it, wordForms, includeBaseForms, matchField));
          if (hits.length >= maxResults) {
            truncated = true;
            break;
          }
        }
      }
      if (truncated) break;
    }

    onProgress?.([...hits], scanned, totalBooks);
    if (truncated) break;
  }

  return { hits, parsedRef, truncated, scannedBooks: scanned, totalBooks };
}
