import type { LanguageCode, WordFormKind } from '../types/quiz';

export type DictKind = 'v' | 'n' | 'a' | 'b' | 'r' | 'd' | 'x';

/** Compact index row emitted by scripts/build_dictionary.py: [lemma, kind, gloss, bucket, tag] */
export type DictIndexRow = [
  lemma: string,
  kind: DictKind,
  gloss: string,
  bucket: string,
  tag: string,
];

export interface DictIndexEntry {
  lemma: string;
  folded: string;
  kind: DictKind;
  gloss: string;
  glossLower: string;
  bucket: string;
  tag: string;
  rank: number;
}

export type DictMatchType = 'exact' | 'inflected' | 'prefix' | 'gloss' | 'substring';

export interface DictSearchHit {
  lemma: string;
  kind: DictKind;
  gloss: string;
  bucket: string;
  tag: string;
  matchType: DictMatchType;
  /** The exact surface form typed by the user when matched via reverse inflection lookup. */
  matchedForm?: string;
}

export interface DictTable {
  title: string;
  subtitle?: string;
  headers: string[];
  rows: string[][];
}

export interface RawDictEntry {
  k?: DictKind;
  t?: string;
  /** Pre-built closed-class tables: [title, headers, rows][] */
  tbl?: [string, string[], string[][]][];
  /** Fallback attested forms when full morphological generation was unavailable */
  att?: string[];
  // Polish & Czech & German & Spanish & French & Croatian & Bosnian compact verb fields
  pr?: string[];
  pa?: string[];
  ps?: string[];
  ao?: string[];
  fu?: string[];
  im?: string[];
  pt?: string[];
  k1?: string[];
  k2?: string[];
  ip?: string[];
  co?: string[];
  sp?: string[];
  si?: string[];
  ex?: string[];
  // Noun & Adjective & Adverb & Function-word compact fields
  s?: string[];
  p?: string[];
  c?: string[][];
  cmp?: string[];
  st?: string;
  f?: string[];
  ap?: string;
  inv?: 1;
  gov?: string[];
  var?: string[];
}

export interface ResolvedDictEntry {
  lemma: string;
  kind: DictKind;
  gloss: string;
  tag: string;
  tables: DictTable[];
  attested?: string[];
  invariable?: boolean;
}

export type NounGenderTone = 'm' | 'm-inan' | 'm-anim' | 'm-pers' | 'f' | 'n';

export const NOUN_GENDER_META: Record<NounGenderTone, { label: string }> = {
  m: { label: 'Masculine' },
  'm-inan': { label: 'Masculine inanimate' },
  'm-anim': { label: 'Masculine animate' },
  'm-pers': { label: 'Masculine personal' },
  f: { label: 'Feminine' },
  n: { label: 'Neuter' },
};

/**
 * Resolve a noun's grammatical gender tone for gender-coded Swiss accent colors:
 * - Masculine inanimate (m.inan.) -> dark blue
 * - Masculine personal  (m.pers.) -> royal blue
 * - Masculine animate   (m.anim.) -> light blue
 * - Masculine generic   (der/el)  -> blue
 * - Neuter              (n./das)  -> green
 * - Feminine            (f./die/la) -> red
 */
export function resolveNounGenderTone(
  kind: DictKind,
  tag?: string | null
): NounGenderTone | null {
  if (kind !== 'n' || !tag) return null;
  const t = tag.trim().toLowerCase();
  if (!t || t === 'el/la' || t === 'le/la') return null;
  if (t.includes('m.inan')) return 'm-inan';
  if (t.includes('m.anim')) return 'm-anim';
  if (t.includes('m.pers')) return 'm-pers';
  if (
    t === 'm.' ||
    t.endsWith('· m.') ||
    t.startsWith('der ') ||
    t.startsWith('el ') ||
    t.startsWith('le ')
  ) {
    return 'm';
  }
  if (t === 'f.' || t.endsWith('· f.') || t.startsWith('die ') || t.startsWith('la ')) {
    return 'f';
  }
  if (t === 'n.' || t.endsWith('· n.') || t.startsWith('das ')) {
    return 'n';
  }
  return null;
}

export const DICT_KIND_LABELS: Record<DictKind, { label: string; plural: string; shortTag: string }> = {
  v: { label: 'Verb', plural: 'Verbs', shortTag: 'V' },
  n: { label: 'Noun', plural: 'Nouns', shortTag: 'N' },
  a: { label: 'Adjective', plural: 'Adjectives', shortTag: 'ADJ' },
  b: { label: 'Adverb', plural: 'Adverbs', shortTag: 'ADV' },
  r: { label: 'Pronoun', plural: 'Pronouns', shortTag: 'PRON' },
  d: { label: 'Article', plural: 'Articles', shortTag: 'ART' },
  x: { label: 'Other', plural: 'Other', shortTag: 'INV' },
};

export const DICT_KINDS_BY_LANG: Record<LanguageCode, DictKind[]> = {
  pl: ['v', 'n', 'a', 'b', 'r', 'x'],
  de: ['v', 'n', 'a', 'b', 'r', 'd', 'x'],
  cs: ['v', 'n', 'a', 'b', 'r', 'x'],
  es: ['v', 'n', 'a', 'b', 'r', 'd', 'x'],
  fr: ['v', 'n', 'a', 'b', 'r', 'd', 'x'],
  hr: ['v', 'n', 'a', 'b', 'r', 'x'],
  bs: ['v', 'n', 'a', 'b', 'r', 'x'],
};

/** Resolve a human-readable POS badge & compact short tag, refining 'x' into Prep/Conj/Part/Num/Interj. */
export function resolveEntryPosDisplay(
  kind: DictKind,
  tag?: string | null
): { label: string; shortTag: string } {
  if (kind !== 'x' || !tag) {
    return {
      label: DICT_KIND_LABELS[kind].label,
      shortTag: DICT_KIND_LABELS[kind].shortTag,
    };
  }
  const t = tag.toLowerCase();
  if (t.startsWith('prep.')) return { label: 'Preposition', shortTag: 'PREP' };
  if (t.startsWith('conj.') && t.includes('particle')) return { label: 'Conj. / Particle', shortTag: 'CONJ' };
  if (t.startsWith('particle') && t.includes('conj.')) return { label: 'Particle / Conj.', shortTag: 'PART' };
  if (t.startsWith('conj.')) return { label: 'Conjunction', shortTag: 'CONJ' };
  if (t.startsWith('particle')) return { label: 'Particle', shortTag: 'PART' };
  if (t.startsWith('num.')) return { label: 'Numeral', shortTag: 'NUM' };
  if (t.startsWith('interj.')) return { label: 'Interjection', shortTag: 'INTJ' };
  return { label: 'Function Word', shortTag: 'FUNC' };
}

export const FEATURED_WORDS: Record<
  LanguageCode,
  { lemma: string; kind: DictKind; gender?: NounGenderTone }[]
> = {
  pl: [
    { lemma: 'być', kind: 'v' },
    { lemma: 'chcieć', kind: 'v' },
    { lemma: 'móc', kind: 'v' },
    { lemma: 'człowiek', kind: 'n', gender: 'm-pers' },
    { lemma: 'pies', kind: 'n', gender: 'm-anim' },
    { lemma: 'dom', kind: 'n', gender: 'm-inan' },
    { lemma: 'kobieta', kind: 'n', gender: 'f' },
    { lemma: 'dziecko', kind: 'n', gender: 'n' },
    { lemma: 'dobry', kind: 'a' },
  ],
  de: [
    { lemma: 'sein', kind: 'v' },
    { lemma: 'sprechen', kind: 'v' },
    { lemma: 'aufmachen', kind: 'v' },
    { lemma: 'Mann', kind: 'n', gender: 'm' },
    { lemma: 'Frau', kind: 'n', gender: 'f' },
    { lemma: 'Kind', kind: 'n', gender: 'n' },
    { lemma: 'gut', kind: 'a' },
    { lemma: 'der', kind: 'd' },
  ],
  cs: [
    { lemma: 'být', kind: 'v' },
    { lemma: 'chtít', kind: 'v' },
    { lemma: 'člověk', kind: 'n', gender: 'm-anim' },
    { lemma: 'dům', kind: 'n', gender: 'm-inan' },
    { lemma: 'žena', kind: 'n', gender: 'f' },
    { lemma: 'dítě', kind: 'n', gender: 'n' },
    { lemma: 'mladý', kind: 'a' },
    { lemma: 'já', kind: 'r' },
  ],
  es: [
    { lemma: 'ser', kind: 'v' },
    { lemma: 'querer', kind: 'v' },
    { lemma: 'hablar', kind: 'v' },
    { lemma: 'sentir', kind: 'v' },
    { lemma: 'hombre', kind: 'n', gender: 'm' },
    { lemma: 'casa', kind: 'n', gender: 'f' },
    { lemma: 'bueno', kind: 'a' },
    { lemma: 'él', kind: 'r' },
  ],
  fr: [
    { lemma: 'être', kind: 'v' },
    { lemma: 'avoir', kind: 'v' },
    { lemma: 'aller', kind: 'v' },
    { lemma: 'faire', kind: 'v' },
    { lemma: 'homme', kind: 'n', gender: 'm' },
    { lemma: 'maison', kind: 'n', gender: 'f' },
    { lemma: 'beau', kind: 'a' },
    { lemma: 'le', kind: 'd' },
  ],
  hr: [
    { lemma: 'biti', kind: 'v' },
    { lemma: 'htjeti', kind: 'v' },
    { lemma: 'pisati', kind: 'v' },
    { lemma: 'čovjek', kind: 'n', gender: 'm-anim' },
    { lemma: 'vlak', kind: 'n', gender: 'm-inan' },
    { lemma: 'kuća', kind: 'n', gender: 'f' },
    { lemma: 'dijete', kind: 'n', gender: 'n' },
    { lemma: 'dobar', kind: 'a' },
    { lemma: 'tko', kind: 'r' },
  ],
  bs: [
    { lemma: 'biti', kind: 'v' },
    { lemma: 'htjeti', kind: 'v' },
    { lemma: 'pisati', kind: 'v' },
    { lemma: 'čovjek', kind: 'n', gender: 'm-anim' },
    { lemma: 'voz', kind: 'n', gender: 'm-inan' },
    { lemma: 'kahva', kind: 'n', gender: 'f' },
    { lemma: 'dijete', kind: 'n', gender: 'n' },
    { lemma: 'lijep', kind: 'a' },
    { lemma: 'ko', kind: 'r' },
  ],
};

/** Fold diacritics and special Latin letters (ł→l, đ→d, ß→ss, œ→oe, æ→ae) to lowercase ASCII. */
export function foldSearchText(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/ł/g, 'l')
    .replace(/đ/g, 'd')
    .replace(/ß|ẞ/g, 'ss')
    .replace(/œ/g, 'oe')
    .replace(/æ/g, 'ae')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
}

/** Map a word to its single-letter dictionary shard bucket (a..z or '_'). */
export function bucketOfWord(word: string): string {
  const folded = foldSearchText(word);
  for (const ch of folded) {
    if (ch >= 'a' && ch <= 'z') return ch;
  }
  return '_';
}

/** Collapse quiz sub-kinds (participle/gerund/transgressive) into their dictionary verb kind. */
export function normalizeDictKind(kind: WordFormKind): DictKind {
  if (kind === 'p' || kind === 'g' || kind === 't') return 'v';
  return kind;
}

const AUXILIARY_PARTICLES = new Set([
  'no',
  'nie',
  'by',
  'sie',
  'se',
  'am',
  'jsem',
  'jsi',
  'jsme',
  'jste',
  'bych',
  'bys',
  'bychom',
  'byste',
  'bede',
  'bedziesz',
  'bedzie',
  'bedziemy',
  'bedziecie',
  'beda',
  'budu',
  'budes',
  'bude',
  'budeme',
  'budete',
  'budou',
  'der',
  'die',
  'das',
  'den',
  'dem',
  'des',
  'el',
  'la',
  'los',
  'las',
  'el/la',
  'los/las',
  'le',
  'les',
  'le/la',
  'l',
  'd',
  'un',
  'une',
  'du',
  'de',
  'ne',
  'pas',
  'en',
  'sam',
  'si',
  'je',
  'smo',
  'ste',
  'su',
  'cu',
  'ces',
  'ce',
  'cemo',
  'cete',
  'bih',
  'bi',
  'bismo',
  'biste',
]);

/**
 * Return true when an inflection table cell contains the queried/matched surface form.
 * Handles slash alternatives ("Kind / Kinde"), multi-word compounds ("chtěl jsem",
 * "mache auf", "das Kind", "l'eau"), and diacritic-insensitive matches without false positives
 * on auxiliary particles.
 */
export function cellMatchesSurface(cell: string, surface: string): boolean {
  const target = foldSearchText(surface);
  if (!target || !cell || cell === '—') return false;

  const variants = cell.split(/\s*[/·,]\s*/);
  for (const rawVar of variants) {
    const cleaned = rawVar.replace(/\([^)]*\)/g, '').trim();
    if (!cleaned) continue;
    const foldedVar = foldSearchText(cleaned);
    if (foldedVar === target) return true;

    const tokens = foldedVar.split(/[\s'’]+/).filter(Boolean);
    if (tokens.length > 1) {
      for (const tok of tokens) {
        if (tok === target && !AUXILIARY_PARTICLES.has(tok)) {
          return true;
        }
      }
    }
  }
  return false;
}

// ─── Lazy Caches (with in-flight promise deduplication) ──────────────────────

interface CachedIndex {
  rows: DictIndexEntry[];
  byKey: Map<string, DictIndexEntry>;
}

const indexCache = new Map<LanguageCode, Promise<CachedIndex>>();
const entryShardCache = new Map<string, Promise<Record<string, RawDictEntry>>>();
const revShardCache = new Map<string, Promise<Record<string, string[]>>>();

export function clearDictionaryCache(): void {
  indexCache.clear();
  entryShardCache.clear();
  revShardCache.clear();
}

export function loadDictionaryIndex(lang: LanguageCode): Promise<CachedIndex> {
  const existing = indexCache.get(lang);
  if (existing) return existing;

  const promise = fetch(`/data/dict/${lang}/index.json`)
    .then((res) => {
      if (!res.ok) throw new Error(`Failed to load ${lang} dictionary index (${res.status})`);
      return res.json() as Promise<DictIndexRow[]>;
    })
    .then((rawRows) => {
      const rows: DictIndexEntry[] = [];
      const byKey = new Map<string, DictIndexEntry>();
      for (let i = 0; i < rawRows.length; i++) {
        const [lemma, kind, gloss, bucket, tag] = rawRows[i];
        const item: DictIndexEntry = {
          lemma,
          folded: foldSearchText(lemma),
          kind,
          gloss,
          glossLower: gloss.toLowerCase(),
          bucket,
          tag,
          rank: i,
        };
        rows.push(item);
        byKey.set(`${lemma}|${kind}`, item);
      }
      return { rows, byKey };
    })
    .catch((err) => {
      indexCache.delete(lang);
      throw err;
    });

  indexCache.set(lang, promise);
  return promise;
}

function loadEntryShard(
  lang: LanguageCode,
  bucket: string
): Promise<Record<string, RawDictEntry>> {
  const cacheKey = `${lang}:${bucket}`;
  const existing = entryShardCache.get(cacheKey);
  if (existing) return existing;

  const promise = fetch(`/data/dict/${lang}/entries/${bucket}.json`)
    .then((res) => {
      if (!res.ok) return {} as Record<string, RawDictEntry>;
      return res.json() as Promise<Record<string, RawDictEntry>>;
    })
    .catch(() => {
      entryShardCache.delete(cacheKey);
      return {} as Record<string, RawDictEntry>;
    });

  entryShardCache.set(cacheKey, promise);
  return promise;
}

function loadReverseShard(
  lang: LanguageCode,
  bucket: string
): Promise<Record<string, string[]>> {
  const cacheKey = `${lang}:${bucket}`;
  const existing = revShardCache.get(cacheKey);
  if (existing) return existing;

  const promise = fetch(`/data/dict/${lang}/rev/${bucket}.json`)
    .then((res) => {
      if (!res.ok) return {} as Record<string, string[]>;
      return res.json() as Promise<Record<string, string[]>>;
    })
    .catch(() => {
      revShardCache.delete(cacheKey);
      return {} as Record<string, string[]>;
    });

  revShardCache.set(cacheKey, promise);
  return promise;
}

// ─── Search (Lemma + Reverse Inflected Form + English Meaning) ───────────────

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export async function searchDictionary(
  lang: LanguageCode,
  query: string,
  kindFilter: 'all' | DictKind = 'all',
  limit = 28
): Promise<DictSearchHit[]> {
  const trimmed = query.trim();
  if (!trimmed) return [];

  const { rows, byKey } = await loadDictionaryIndex(lang);
  const qLower = trimmed.toLowerCase();
  const qFold = foldSearchText(trimmed);
  if (!qFold) return [];

  // Run reverse lookup in parallel for single-word queries (e.g., "chciałem", "dzieciom", "fueron")
  let revKeys: string[] = [];
  if (!/\s/.test(qFold)) {
    const revShard = await loadReverseShard(lang, bucketOfWord(qFold));
    revKeys = revShard[qFold] ?? [];
  } else {
    // Also support separable German forms like "mache auf"
    const revShard = await loadReverseShard(lang, bucketOfWord(qFold));
    revKeys = revShard[qFold] ?? [];
  }

  interface ScoredHit {
    priority: number;
    rank: number;
    hit: DictSearchHit;
  }

  const byHitKey = new Map<string, ScoredHit>();
  const putHit = (item: DictIndexEntry, priority: number, matchType: DictMatchType, matchedForm?: string) => {
    if (kindFilter !== 'all' && item.kind !== kindFilter) return;
    const key = `${item.lemma}|${item.kind}`;
    const prev = byHitKey.get(key);
    if (!prev || priority < prev.priority) {
      byHitKey.set(key, {
        priority,
        rank: item.rank,
        hit: {
          lemma: item.lemma,
          kind: item.kind,
          gloss: item.gloss,
          bucket: item.bucket,
          tag: item.tag,
          matchType,
          matchedForm,
        },
      });
    }
  };

  // 1. Reverse inflected-form hits
  for (const rKey of revKeys) {
    const item = byKey.get(rKey);
    if (item) {
      putHit(item, 2, 'inflected', trimmed);
    }
  }

  // 2. Scan index for exact lemma, prefix lemma, English gloss, and substring matches
  const wordBoundaryRe = qLower.length >= 2 ? new RegExp(`\\b${escapeRegex(qLower)}\\b`) : null;
  for (const item of rows) {
    if (kindFilter !== 'all' && item.kind !== kindFilter) continue;

    if (item.lemma.toLowerCase() === qLower) {
      putHit(item, 0, 'exact');
    } else if (item.folded === qFold) {
      putHit(item, 1, 'exact');
    } else if (item.folded.startsWith(qFold)) {
      putHit(item, 3, 'prefix');
    } else if (qLower.length >= 2 && item.glossLower) {
      if (
        item.glossLower === qLower ||
        item.glossLower === `to ${qLower}` ||
        (wordBoundaryRe && wordBoundaryRe.test(item.glossLower))
      ) {
        putHit(item, 4, 'gloss');
      } else if (qFold.length >= 3 && item.folded.includes(qFold)) {
        putHit(item, 5, 'substring');
      } else if (qLower.length >= 3 && item.glossLower.includes(qLower)) {
        putHit(item, 6, 'gloss');
      }
    } else if (qFold.length >= 3 && item.folded.includes(qFold)) {
      putHit(item, 5, 'substring');
    }
  }

  return Array.from(byHitKey.values())
    .sort((a, b) => (a.priority !== b.priority ? a.priority - b.priority : a.rank - b.rank))
    .slice(0, limit)
    .map((x) => x.hit);
}

// ─── Paradigm Expansion (Compact JSON → Full Human-Readable Tables) ──────────

function dash(val: string | undefined): string {
  return val && val.trim() ? val.trim() : '—';
}

function expandPolishTables(lemma: string, raw: RawDictEntry): DictTable[] {
  const tables: DictTable[] = [];

  if (raw.k === 'v') {
    const pr = raw.pr ?? [];
    const fu = raw.fu ?? [];
    const pa = raw.pa ?? [];
    const im = raw.im ?? [];
    const pt = raw.pt ?? [];
    const isPerf = raw.t === 'perf.';
    const hasFu = fu.some(Boolean);
    const persons = ['1sg (ja)', '2sg (ty)', '3sg (on/ona/ono)', '1pl (my)', '2pl (wy)', '3pl (oni/one)'];

    if (pr.some(Boolean) || hasFu) {
      tables.push({
        title: hasFu ? 'Present & Future' : isPerf ? 'Simple Future (Perfective)' : 'Present Tense',
        headers: hasFu ? ['Person', 'Present', 'Future'] : ['Person', isPerf ? 'Future' : 'Present'],
        rows: persons.map((p, i) =>
          hasFu ? [p, dash(pr[i]), dash(fu[i])] : [p, dash(pr[i])]
        ),
      });
    }

    // Past: pa = [m_3sg, m_agl_stem, f, n, mp, fp]
    const [m3 = '', mAgl = '', f = '', n = '', mp = '', fp = ''] = pa;
    if (m3 || f || mp) {
      const mStem = mAgl || m3;
      tables.push({
        title: 'Past Tense',
        headers: ['Person', 'm. / m.pl.', 'f. / non-m.pl.', 'n.'],
        rows: [
          ['1sg (ja)', mStem ? `${mStem}em` : '—', f ? `${f}m` : '—', '—'],
          ['2sg (ty)', mStem ? `${mStem}eś` : '—', f ? `${f}ś` : '—', '—'],
          ['3sg', dash(m3), dash(f), dash(n)],
          ['1pl (my)', mp ? `${mp}śmy` : '—', fp ? `${fp}śmy` : '—', '—'],
          ['2pl (wy)', mp ? `${mp}ście` : '—', fp ? `${fp}ście` : '—', '—'],
          ['3pl', dash(mp), dash(fp), '—'],
        ],
      });

      // Conditional uses non-agglutinating 3sg masc stem (mógłbym, niósłbym)
      const mCond = m3 || mStem;
      tables.push({
        title: 'Conditional',
        headers: ['Person', 'm. / m.pl.', 'f. / non-m.pl.', 'n.'],
        rows: [
          ['1sg (ja)', mCond ? `${mCond}bym` : '—', f ? `${f}bym` : '—', '—'],
          ['2sg (ty)', mCond ? `${mCond}byś` : '—', f ? `${f}byś` : '—', '—'],
          ['3sg', mCond ? `${mCond}by` : '—', f ? `${f}by` : '—', n ? `${n}by` : '—'],
          ['1pl (my)', mp ? `${mp}byśmy` : '—', fp ? `${fp}byśmy` : '—', '—'],
          ['2pl (wy)', mp ? `${mp}byście` : '—', fp ? `${fp}byście` : '—', '—'],
          ['3pl', mp ? `${mp}by` : '—', fp ? `${fp}by` : '—', '—'],
        ],
      });
    }

    // Imperfective compound future (będę + inf. OR będę + l-participle)
    if (raw.t === 'impf.' && !hasFu && m3) {
      const aux = ['będę', 'będziesz', 'będzie', 'będziemy', 'będziecie', 'będą'];
      const lPart = [
        `${m3} / ${f}`,
        `${m3} / ${f}`,
        `${m3} / ${f} / ${n}`,
        `${mp} / ${fp}`,
        `${mp} / ${fp}`,
        `${mp} / ${fp}`,
      ];
      tables.push({
        title: 'Compound Future (Imperfective)',
        subtitle: 'Either infinitive or l-participle is valid in standard Polish',
        headers: ['Person', 'będę + infinitive', 'będę + l-participle'],
        rows: persons.map((p, i) => [p, `${aux[i]} ${lemma}`, `${aux[i]} ${lPart[i]}`]),
      });
    }

    const extraRows: string[][] = [];
    if (im.some(Boolean)) {
      extraRows.push(['Imperative (ty / my / wy)', `${dash(im[0])} · ${dash(im[1])} · ${dash(im[2])}`]);
    }
    if (pt[0]) extraRows.push(['Active participle (-ący)', pt[0]]);
    if (pt[1]) extraRows.push(['Passive participle (-ny / -ty)', pt[1]]);
    if (pt[2]) extraRows.push(['Contemporary adverbial (-ąc)', pt[2]]);
    if (pt[3]) extraRows.push(['Anterior adverbial (-łszy / -wszy)', pt[3]]);
    if (pt[4]) extraRows.push(['Impersonal past (-no / -to)', pt[4]]);
    if (pt[5]) extraRows.push(['Verbal noun (-nie / -cie)', pt[5]]);
    if (extraRows.length > 0) {
      tables.push({
        title: 'Imperative & Non-finite Forms',
        headers: ['Form', 'Polish'],
        rows: extraRows,
      });
    }
  } else if (raw.k === 'n') {
    const cases = [
      'Nom (Mianownik)',
      'Gen (Dopełniacz)',
      'Dat (Celownik)',
      'Acc (Biernik)',
      'Inst (Narzędnik)',
      'Loc (Miejscownik)',
      'Voc (Wołacz)',
    ];
    const sg = raw.s ?? [];
    const pl = raw.p ?? [];
    tables.push({
      title: 'Noun Declension (7 Cases)',
      headers: ['Case', 'Singular', 'Plural'],
      rows: cases.map((label, i) => [label, dash(sg[i]), dash(pl[i])]),
    });
  } else if (raw.k === 'a' && raw.c) {
    const cases =
      raw.c.length >= 7
        ? ['Nom', 'Gen', 'Dat', 'Acc', 'Inst', 'Loc', 'Voc']
        : ['Nom', 'Gen', 'Dat', 'Acc', 'Inst', 'Loc'];
    tables.push({
      title: `Declension (${cases.length} Cases × Gender)`,
      headers: ['Case', 'm.sg.', 'n.sg.', 'f.sg.', 'm.pl.', 'non-m.pl.'],
      rows: cases.map((c, i) => [c, ...(raw.c?.[i] ?? []).map(dash)]),
    });
    if (raw.cmp && raw.cmp.some(Boolean)) {
      tables.push({
        title: 'Comparison',
        headers: ['Positive', 'Comparative', 'Superlative'],
        rows: [[lemma, dash(raw.cmp[0]), dash(raw.cmp[1])]],
      });
    }
  }

  return tables;
}

function expandCzechTables(lemma: string, raw: RawDictEntry): DictTable[] {
  const tables: DictTable[] = [];

  if (raw.k === 'v') {
    const pr = raw.pr ?? [];
    const fu = raw.fu ?? [];
    const pa = raw.pa ?? [];
    const im = raw.im ?? [];
    const pt = raw.pt ?? [];
    const isPerf = raw.t === 'perf.';
    const hasFu = fu.some(Boolean);
    const persons = ['1sg (já)', '2sg (ty)', '3sg (on/ona/ono)', '1pl (my)', '2pl (vy)', '3pl (oni/ony)'];

    if (pr.some(Boolean) || hasFu) {
      tables.push({
        title: hasFu ? 'Present & Future' : isPerf ? 'Simple Future (Perfective)' : 'Present Tense',
        headers: hasFu ? ['Person', 'Present', 'Future'] : ['Person', isPerf ? 'Future' : 'Present'],
        rows: persons.map((p, i) =>
          hasFu ? [p, dash(pr[i]), dash(fu[i])] : [p, dash(pr[i])]
        ),
      });
    }

    // Past: pa = [m, f, n, mp, fp]
    const [m = '', f = '', n = '', mp = '', fp = ''] = pa;
    if (m || f || mp) {
      tables.push({
        title: 'Past Tense',
        headers: ['Person', 'm. / m.pl.', 'f. / non-m.pl.', 'n.'],
        rows: [
          ['1sg (já)', m ? `${m} jsem` : '—', f ? `${f} jsem` : '—', '—'],
          ['2sg (ty)', m ? `${m} jsi` : '—', f ? `${f} jsi` : '—', '—'],
          ['3sg', dash(m), dash(f), dash(n)],
          ['2sg formal (vy)', m ? `${m} jste` : '—', f ? `${f} jste` : '—', '—'],
          ['1pl (my)', mp ? `${mp} jsme` : '—', fp ? `${fp} jsme` : '—', '—'],
          ['2pl (vy)', mp ? `${mp} jste` : '—', fp ? `${fp} jste` : '—', '—'],
          ['3pl', dash(mp), dash(fp), '—'],
        ],
      });

      tables.push({
        title: 'Conditional',
        headers: ['Person', 'm. / m.pl.', 'f. / non-m.pl.', 'n.'],
        rows: [
          ['1sg (já)', m ? `${m} bych` : '—', f ? `${f} bych` : '—', '—'],
          ['2sg (ty)', m ? `${m} bys` : '—', f ? `${f} bys` : '—', '—'],
          ['3sg', m ? `${m} by` : '—', f ? `${f} by` : '—', n ? `${n} by` : '—'],
          ['1pl (my)', mp ? `${mp} bychom` : '—', fp ? `${fp} bychom` : '—', '—'],
          ['2pl (vy)', mp ? `${mp} byste` : '—', fp ? `${fp} byste` : '—', '—'],
          ['3pl', mp ? `${mp} by` : '—', fp ? `${fp} by` : '—', '—'],
        ],
      });
    }

    if (raw.t === 'impf.' && !hasFu) {
      const aux = ['budu', 'budeš', 'bude', 'budeme', 'budete', 'budou'];
      tables.push({
        title: 'Compound Future (Imperfective)',
        headers: ['Person', 'Future'],
        rows: persons.map((p, i) => [p, `${aux[i]} ${lemma}`]),
      });
    }

    const extraRows: string[][] = [];
    if (im.some(Boolean)) {
      extraRows.push(['Imperative (ty / my / vy)', `${dash(im[0])} · ${dash(im[1])} · ${dash(im[2])}`]);
    }
    if (pt[0] || pt[1] || pt[2]) {
      extraRows.push(['Passive participle (m. / f. / n.)', `${dash(pt[0])} / ${dash(pt[1])} / ${dash(pt[2])}`]);
    }
    if (pt[3]) extraRows.push(['Active participle (-ící / -oucí)', pt[3]]);
    if (pt[4]) extraRows.push(['Present transgressive (přechodník)', pt[4]]);
    if (pt[5]) extraRows.push(['Past transgressive', pt[5]]);
    if (extraRows.length > 0) {
      tables.push({
        title: 'Imperative & Non-finite Forms',
        headers: ['Form', 'Czech'],
        rows: extraRows,
      });
    }
  } else if (raw.k === 'n') {
    const cases = [
      '1. Nom (1. pád)',
      '2. Gen (2. pád)',
      '3. Dat (3. pád)',
      '4. Acc (4. pád)',
      '5. Voc (5. pád)',
      '6. Loc (6. pád)',
      '7. Inst (7. pád)',
    ];
    const sg = raw.s ?? [];
    const pl = raw.p ?? [];
    tables.push({
      title: 'Noun Declension (7 Cases)',
      headers: ['Case', 'Singular', 'Plural'],
      rows: cases.map((label, i) => [label, dash(sg[i]), dash(pl[i])]),
    });
  } else if (raw.k === 'a' && raw.c) {
    const cases =
      raw.c.length >= 7
        ? ['1. Nom', '2. Gen', '3. Dat', '4. Acc', '5. Voc', '6. Loc', '7. Inst']
        : ['1. Nom', '2. Gen', '3. Dat', '4. Acc', '6. Loc', '7. Inst'];
    tables.push({
      title: `Declension (${cases.length} Cases × Gender)`,
      headers: ['Case', 'm.sg.', 'n.sg.', 'f.sg.', 'm.pl.', 'non-m.pl.'],
      rows: cases.map((c, i) => [c, ...(raw.c?.[i] ?? []).map(dash)]),
    });
    if (raw.cmp && raw.cmp.some(Boolean)) {
      tables.push({
        title: 'Comparison',
        headers: ['Positive', 'Comparative', 'Superlative'],
        rows: [[lemma, dash(raw.cmp[0]), dash(raw.cmp[1])]],
      });
    }
  }

  return tables;
}

function expandGermanTables(lemma: string, raw: RawDictEntry): DictTable[] {
  const tables: DictTable[] = [];

  if (raw.k === 'v') {
    const pr = raw.pr ?? [];
    const pa = raw.pa ?? [];
    const k1 = raw.k1 ?? [];
    const k2 = raw.k2 ?? [];
    const im = raw.im ?? [];
    const pt = raw.pt ?? [];
    const persons = ['ich', 'du', 'er / sie / es', 'wir', 'ihr', 'sie / Sie'];

    if (pr.some(Boolean) || pa.some(Boolean)) {
      tables.push({
        title: 'Indicative (Präsens & Präteritum)',
        headers: ['Person', 'Present (Präsens)', 'Preterite (Präteritum)'],
        rows: persons.map((p, i) => [p, dash(pr[i]), dash(pa[i])]),
      });
    }

    if (k1.some(Boolean) || k2.some(Boolean)) {
      tables.push({
        title: 'Subjunctive (Konjunktiv I & II)',
        headers: ['Person', 'Konjunktiv I', 'Konjunktiv II'],
        rows: persons.map((p, i) => [p, dash(k1[i]), dash(k2[i])]),
      });
    }

    const extraRows: string[][] = [];
    if (im.some(Boolean)) {
      extraRows.push(['Imperative (du / ihr / Sie)', `${dash(im[0])} · ${dash(im[1])} · ${dash(im[2])}`]);
    }
    if (pt[0]) extraRows.push(['Present participle (Partizip I)', pt[0]]);
    if (pt[1]) extraRows.push(['Past participle (Partizip II)', pt[1]]);
    if (extraRows.length > 0) {
      tables.push({
        title: 'Imperative & Participles',
        headers: ['Form', 'German'],
        rows: extraRows,
      });
    }
  } else if (raw.k === 'n') {
    const sg = raw.s ?? [];
    const pl = raw.p ?? [];
    const tag = raw.t ?? '';
    const sgArts = tag.startsWith('der')
      ? ['der', 'den', 'dem', 'des']
      : tag.startsWith('die')
        ? ['die', 'die', 'der', 'der']
        : tag.startsWith('das')
          ? ['das', 'das', 'dem', 'des']
          : ['', '', '', ''];
    const plArts = ['die', 'die', 'den', 'der'];
    const cases = ['Nominative', 'Accusative', 'Dative', 'Genitive'];

    tables.push({
      title: 'Noun Declension (4 Cases)',
      headers: ['Case', 'Singular', 'Plural'],
      rows: cases.map((c, i) => [
        c,
        sg[i] ? (sgArts[i] ? `${sgArts[i]} ${sg[i]}` : sg[i]) : '—',
        pl[i] ? `${plArts[i]} ${pl[i]}` : '—',
      ]),
    });
  } else if (raw.k === 'a' && raw.st) {
    const s = raw.st;
    tables.push({
      title: 'Weak Declension (after der / die / das)',
      headers: ['Case', 'Masc.', 'Fem.', 'Neut.', 'Plural'],
      rows: [
        ['Nom', `${s}e`, `${s}e`, `${s}e`, `${s}en`],
        ['Acc', `${s}en`, `${s}e`, `${s}e`, `${s}en`],
        ['Dat', `${s}en`, `${s}en`, `${s}en`, `${s}en`],
        ['Gen', `${s}en`, `${s}en`, `${s}en`, `${s}en`],
      ],
    });
    tables.push({
      title: 'Mixed Declension (after ein / kein / mein)',
      headers: ['Case', 'Masc.', 'Fem.', 'Neut.', 'Plural'],
      rows: [
        ['Nom', `${s}er`, `${s}e`, `${s}es`, `${s}en`],
        ['Acc', `${s}en`, `${s}e`, `${s}es`, `${s}en`],
        ['Dat', `${s}en`, `${s}en`, `${s}en`, `${s}en`],
        ['Gen', `${s}en`, `${s}en`, `${s}en`, `${s}en`],
      ],
    });
    tables.push({
      title: 'Strong Declension (no article)',
      headers: ['Case', 'Masc.', 'Fem.', 'Neut.', 'Plural'],
      rows: [
        ['Nom', `${s}er`, `${s}e`, `${s}es`, `${s}e`],
        ['Acc', `${s}en`, `${s}e`, `${s}es`, `${s}e`],
        ['Dat', `${s}em`, `${s}er`, `${s}em`, `${s}en`],
        ['Gen', `${s}en`, `${s}er`, `${s}en`, `${s}er`],
      ],
    });
    if (raw.cmp && raw.cmp.some(Boolean)) {
      tables.push({
        title: 'Comparison',
        headers: ['Positive', 'Comparative', 'Superlative'],
        rows: [[lemma, dash(raw.cmp[0]), dash(raw.cmp[1])]],
      });
    }
  }

  return tables;
}

function esRaToSe(form: string | undefined): string {
  if (!form) return '—';
  if (form.endsWith('ramos')) return `${form.slice(0, -5)}semos`;
  if (form.endsWith('rais')) return `${form.slice(0, -4)}seis`;
  if (form.endsWith('ras')) return `${form.slice(0, -3)}ses`;
  if (form.endsWith('ran')) return `${form.slice(0, -3)}sen`;
  if (form.endsWith('ra')) return `${form.slice(0, -2)}se`;
  return form;
}

function expandSpanishTables(lemma: string, raw: RawDictEntry): DictTable[] {
  const tables: DictTable[] = [];

  if (raw.k === 'v') {
    const pr = raw.pr ?? [];
    const pt = raw.pt ?? [];
    const ip = raw.ip ?? [];
    const fu = raw.fu ?? [];
    const co = raw.co ?? [];
    const sp = raw.sp ?? [];
    const si = raw.si ?? [];
    const im = raw.im ?? [];
    const ex = raw.ex ?? [];
    const persons = ['yo', 'tú', 'él / ella / Ud.', 'nosotros', 'vosotros', 'ellos / Uds.'];

    tables.push({
      title: 'Indicative — Present, Preterite & Imperfect',
      headers: ['Person', 'Present', 'Preterite', 'Imperfect'],
      rows: persons.map((p, i) => [p, dash(pr[i]), dash(pt[i]), dash(ip[i])]),
    });

    tables.push({
      title: 'Indicative — Future & Conditional',
      headers: ['Person', 'Future', 'Conditional'],
      rows: persons.map((p, i) => [p, dash(fu[i]), dash(co[i])]),
    });

    tables.push({
      title: 'Subjunctive',
      headers: ['Person', 'Present Subj.', 'Imperfect (-ra)', 'Imperfect (-se)'],
      rows: persons.map((p, i) => [p, dash(sp[i]), dash(si[i]), esRaToSe(si[i])]),
    });

    tables.push({
      title: 'Imperative',
      headers: ['Person', 'Affirmative', 'Negative'],
      rows: [
        ['tú', dash(im[0]), sp[1] ? `no ${sp[1]}` : '—'],
        ['usted', dash(im[1]), sp[2] ? `no ${sp[2]}` : '—'],
        ['vosotros', dash(im[2]), sp[4] ? `no ${sp[4]}` : '—'],
        ['ustedes', dash(im[3]), sp[5] ? `no ${sp[5]}` : '—'],
      ],
    });

    const pp = ex[1] ?? '';
    const ppDisplay =
      pp && pp.endsWith('o')
        ? `${pp} / ${pp.slice(0, -1)}a / ${pp}s / ${pp.slice(0, -1)}as`
        : dash(pp);
    tables.push({
      title: 'Non-finite Forms',
      headers: ['Form', 'Spanish'],
      rows: [
        ['Infinitive', lemma],
        ['Gerund (Gerundio)', dash(ex[0])],
        ['Past participle (Participio)', ppDisplay],
      ],
    });
  } else if (raw.k === 'n' && raw.f) {
    const [sg = lemma, pl = ''] = raw.f;
    const tag = raw.t ?? '';
    const sgArt = tag.startsWith('el ·') ? 'el ' : tag.startsWith('la ·') ? 'la ' : tag === 'el/la' ? 'el/la ' : '';
    const plArt = tag.startsWith('el ·') ? 'los ' : tag.startsWith('la ·') ? 'las ' : tag === 'el/la' ? 'los/las ' : '';
    tables.push({
      title: 'Noun Number',
      headers: ['Number', 'Form'],
      rows: [
        ['Singular', `${sgArt}${sg}`],
        ['Plural', pl ? `${plArt}${pl}` : '—'],
      ],
    });
  } else if (raw.k === 'a' && raw.f) {
    const [ms = '', fs = '', mp = '', fp = ''] = raw.f;
    const rows: string[][] = [
      ['Singular', dash(ms), dash(fs)],
      ['Plural', dash(mp), dash(fp)],
    ];
    if (raw.ap) {
      rows.push(['Before masc. sg. noun', raw.ap, '—']);
    }
    tables.push({
      title: 'Adjective Agreement',
      headers: ['Number', 'Masculine', 'Feminine'],
      rows,
    });
  }

  return tables;
}

const FR_VOWEL_START_RE = /^[aeiouàâäæéèêëîïôöœùûü]/i;

function formatFrenchParticiple(pp: string): string {
  if (!pp) return '—';
  // Invariable irregular participles like été, pu, fallu
  if (pp === 'été' || pp === 'pu' || pp === 'fallu' || pp === 'plu' || pp === 'ri' || pp === 'nui') {
    return `${pp} (invariable)`;
  }
  if (pp === 'dû') return 'dû / due / dus / dues';
  if (pp === 'mû') return 'mû / mue / mus / mues';
  if (pp === 'crû') return 'crû / crue / crus / crues';
  const fem = pp.endsWith('e') ? pp : `${pp}e`;
  const mp = pp.endsWith('s') || pp.endsWith('x') ? pp : `${pp}s`;
  const fp = `${fem}s`;
  return `${pp} / ${fem} / ${mp} / ${fp}`;
}

function expandFrenchTables(lemma: string, raw: RawDictEntry): DictTable[] {
  const tables: DictTable[] = [];

  if (raw.k === 'v') {
    const pr = raw.pr ?? [];
    const ip = raw.ip ?? [];
    const ps = raw.ps ?? [];
    const fu = raw.fu ?? [];
    const co = raw.co ?? [];
    const sp = raw.sp ?? [];
    const si = raw.si ?? [];
    const im = raw.im ?? [];
    const ex = raw.ex ?? [];
    const persons = ["je / j'", 'tu', 'il / elle / on', 'nous', 'vous', 'ils / elles'];

    if (pr.some(Boolean) || ip.some(Boolean) || ps.some(Boolean)) {
      tables.push({
        title: 'Indicative — Présent, Imparfait & Passé simple',
        headers: ['Person', 'Présent', 'Imparfait', 'Passé simple'],
        rows: persons.map((p, i) => [p, dash(pr[i]), dash(ip[i]), dash(ps[i])]),
      });
    }

    if (fu.some(Boolean) || co.some(Boolean)) {
      tables.push({
        title: 'Indicative — Futur simple & Conditionnel',
        headers: ['Person', 'Futur simple', 'Conditionnel'],
        rows: persons.map((p, i) => [p, dash(fu[i]), dash(co[i])]),
      });
    }

    if (sp.some(Boolean) || si.some(Boolean)) {
      tables.push({
        title: 'Subjunctive (Subjonctif)',
        headers: ['Person', 'Présent', 'Imparfait (literary)'],
        rows: persons.map((p, i) => [p, dash(sp[i]), dash(si[i])]),
      });
    }

    if (im.some(Boolean)) {
      tables.push({
        title: 'Imperative (Impératif)',
        headers: ['Addressee', 'Form'],
        rows: [
          ['tu', dash(im[0])],
          ['nous', dash(im[1])],
          ['vous', dash(im[2])],
        ],
      });
    }

    const aux = ex[2] || 'avoir';
    tables.push({
      title: 'Non-finite Forms & Auxiliary',
      headers: ['Form', 'French'],
      rows: [
        ['Infinitive', lemma],
        ['Present participle (Participe présent)', dash(ex[0])],
        ['Past participle (m. / f. / m.pl. / f.pl.)', formatFrenchParticiple(ex[1] ?? '')],
        ['Passé composé auxiliary', aux],
      ],
    });
  } else if (raw.k === 'n' && raw.f) {
    const [sg = lemma, pl = ''] = raw.f;
    const tag = raw.t ?? '';
    const elides = FR_VOWEL_START_RE.test(sg);
    const sgArt = elides
      ? "l'"
      : tag.startsWith('le ·')
        ? 'le '
        : tag.startsWith('la ·')
          ? 'la '
          : tag === 'le/la'
            ? 'le/la '
            : '';
    const plArt = tag.startsWith('le') || tag.startsWith('la') ? 'les ' : '';
    tables.push({
      title: 'Noun Number',
      headers: ['Number', 'Form'],
      rows: [
        ['Singular', `${sgArt}${sg}`],
        ['Plural', pl ? `${plArt}${pl}` : '—'],
      ],
    });
  } else if (raw.k === 'a' && raw.f) {
    const [ms = '', fs = '', mp = '', fp = ''] = raw.f;
    const rows: string[][] = [
      ['Singular', dash(ms), dash(fs)],
      ['Plural', dash(mp), dash(fp)],
    ];
    if (raw.ap) {
      rows.push(['Before masc. sg. vowel / mute h', raw.ap, '—']);
    }
    tables.push({
      title: 'Adjective Agreement',
      headers: ['Number', 'Masculine', 'Feminine'],
      rows,
    });
    if (raw.cmp && raw.cmp.some(Boolean)) {
      tables.push({
        title: 'Comparison',
        headers: ['Positive', 'Comparative', 'Superlative'],
        rows: [[lemma, dash(raw.cmp[0]), dash(raw.cmp[1])]],
      });
    }
  }

  return tables;
}

function expandBhsTables(lemma: string, raw: RawDictEntry, lang: 'hr' | 'bs'): DictTable[] {
  const tables: DictTable[] = [];
  const langLabel = lang === 'bs' ? 'Bosnian' : 'Croatian';

  if (raw.k === 'v') {
    const pr = raw.pr ?? [];
    const pa = raw.pa ?? [];
    const fu = raw.fu ?? [];
    const ao = raw.ao ?? [];
    const im = raw.im ?? [];
    const pt = raw.pt ?? [];
    const persons = ['1sg (ja)', '2sg (ti)', '3sg (on/ona/ono)', '1pl (mi)', '2pl (vi)', '3pl (oni/one/ona)'];

    if (pr.some(Boolean) || fu.some(Boolean)) {
      const isBiti = lemma === 'biti';
      tables.push({
        title: isBiti ? 'Present (Imperfective & Perfective)' : 'Present & Future I',
        subtitle:
          !isBiti && lang === 'bs' && lemma.endsWith('ti')
            ? 'Both separated (pisat ću) and fused (pisaću) Future I are standard in Bosnian'
            : undefined,
        headers: isBiti
          ? ['Person', 'Present (enclitic / full)', 'Perfective / Fut. II']
          : ['Person', 'Present (Prezent)', 'Future I (Futur I)'],
        rows: persons.map((p, i) => [p, dash(pr[i]), dash(fu[i])]),
      });
    }

    // Past (Perfekt): pa = [m, f, n, mp, fp, np]
    const [m = '', f = '', n = '', mp = '', fp = '', np = ''] = pa;
    if (m || f || mp) {
      tables.push({
        title: 'Past Tense (Perfekt)',
        headers: ['Person', 'Masc.', 'Fem.', 'Neut.'],
        rows: [
          ['1sg (ja)', m ? `${m} sam` : '—', f ? `${f} sam` : '—', '—'],
          ['2sg (ti)', m ? `${m} si` : '—', f ? `${f} si` : '—', '—'],
          ['3sg', m ? `${m} je` : '—', f ? `${f} je` : '—', n ? `${n} je` : '—'],
          ['1pl (mi)', mp ? `${mp} smo` : '—', fp ? `${fp} smo` : '—', '—'],
          ['2pl / formal (vi)', mp ? `${mp} ste` : '—', fp ? `${fp} ste` : '—', '—'],
          ['3pl', mp ? `${mp} su` : '—', fp ? `${fp} su` : '—', np ? `${np} su` : '—'],
        ],
      });

      tables.push({
        title: 'Conditional (Kondicional I)',
        headers: ['Person', 'Masc.', 'Fem.', 'Neut.'],
        rows: [
          ['1sg (ja)', m ? `${m} bih` : '—', f ? `${f} bih` : '—', '—'],
          ['2sg (ti)', m ? `${m} bi` : '—', f ? `${f} bi` : '—', '—'],
          ['3sg', m ? `${m} bi` : '—', f ? `${f} bi` : '—', n ? `${n} bi` : '—'],
          ['1pl (mi)', mp ? `${mp} bismo` : '—', fp ? `${fp} bismo` : '—', '—'],
          ['2pl / formal (vi)', mp ? `${mp} biste` : '—', fp ? `${fp} biste` : '—', '—'],
          ['3pl', mp ? `${mp} bi` : '—', fp ? `${fp} bi` : '—', np ? `${np} bi` : '—'],
        ],
      });
    }

    if (ao.some(Boolean)) {
      tables.push({
        title: 'Aorist (Literary / Narrative Past)',
        headers: ['Person', 'Aorist'],
        rows: persons.map((p, i) => [p, dash(ao[i])]),
      });
    }

    const extraRows: string[][] = [];
    if (im.some(Boolean)) {
      extraRows.push(['Imperative (ti / mi / vi)', `${dash(im[0])} · ${dash(im[1])} · ${dash(im[2])}`]);
    }
    if (pt[0] || pt[1] || pt[2]) {
      extraRows.push(['Passive participle (m. / f. / n.)', `${dash(pt[0])} / ${dash(pt[1])} / ${dash(pt[2])}`]);
    }
    if (pt[3]) extraRows.push(['Present verbal adverb (gl. prilog sadašnji)', pt[3]]);
    if (pt[4]) extraRows.push(['Past verbal adverb (gl. prilog prošli)', pt[4]]);
    if (extraRows.length > 0) {
      tables.push({
        title: 'Imperative & Non-finite Forms',
        headers: ['Form', langLabel],
        rows: extraRows,
      });
    }
  } else if (raw.k === 'n') {
    const cases = [
      '1. Nom (Nominativ)',
      '2. Gen (Genitiv)',
      '3. Dat (Dativ)',
      '4. Acc (Akuzativ)',
      '5. Voc (Vokativ)',
      '6. Loc (Lokativ)',
      '7. Inst (Instrumental)',
    ];
    const sg = raw.s ?? [];
    const pl = raw.p ?? [];
    tables.push({
      title: 'Noun Declension (7 Cases)',
      headers: ['Case', 'Singular (Jednina)', 'Plural (Množina)'],
      rows: cases.map((label, i) => [label, dash(sg[i]), dash(pl[i])]),
    });
  } else if (raw.k === 'a' && raw.c) {
    const cases =
      raw.c.length >= 7
        ? ['1. Nom', '2. Gen', '3. Dat', '4. Acc', '5. Voc', '6. Loc', '7. Inst']
        : ['1. Nom', '2. Gen', '3. Dat', '4. Acc', '6. Loc', '7. Inst'];
    tables.push({
      title: `Declension (${cases.length} Cases × Gender)`,
      headers: ['Case', 'm.sg.', 'n.sg.', 'f.sg.', 'm.pl.', 'f.pl.'],
      rows: cases.map((c, i) => [c, ...(raw.c?.[i] ?? []).map(dash)]),
    });
    if (raw.cmp && raw.cmp.some(Boolean)) {
      tables.push({
        title: 'Comparison',
        headers: ['Positive', 'Comparative', 'Superlative'],
        rows: [[lemma, dash(raw.cmp[0]), dash(raw.cmp[1])]],
      });
    }
  }

  return tables;
}

export function expandEntryToTables(
  lang: LanguageCode,
  lemma: string,
  raw: RawDictEntry
): DictTable[] {
  if (raw.tbl && raw.tbl.length > 0) {
    return raw.tbl.map(([title, headers, rows]) => ({ title, headers, rows }));
  }
  if (raw.k === 'b' || raw.k === 'x') {
    const tables: DictTable[] = [];
    if (raw.cmp && raw.cmp.some(Boolean)) {
      tables.push({
        title: 'Comparison',
        headers: ['Positive', 'Comparative', 'Superlative'],
        rows: [[lemma, dash(raw.cmp[0]), dash(raw.cmp[1])]],
      });
    }
    if ((raw.gov && raw.gov.length > 0) || (raw.var && raw.var.length > 0)) {
      const rows: string[][] = [];
      if (raw.gov && raw.gov.length > 0) {
        rows.push(['Governed case(s)', raw.gov.join(' / ')]);
      }
      if (raw.var && raw.var.length > 0) {
        rows.push(['Variants / contractions', raw.var.join(' · ')]);
      }
      tables.push({
        title: 'Usage & Variants',
        headers: ['Property', 'Forms'],
        rows,
      });
    }
    return tables;
  }
  if (lang === 'pl') return expandPolishTables(lemma, raw);
  if (lang === 'cs') return expandCzechTables(lemma, raw);
  if (lang === 'de') return expandGermanTables(lemma, raw);
  if (lang === 'fr') return expandFrenchTables(lemma, raw);
  if (lang === 'hr' || lang === 'bs') return expandBhsTables(lemma, raw, lang);
  return expandSpanishTables(lemma, raw);
}

// ─── Load Single Entry & Quiz-Chip Direct Lookup ─────────────────────────────

export async function loadDictionaryEntry(
  lang: LanguageCode,
  lemma: string,
  kind: DictKind
): Promise<ResolvedDictEntry | null> {
  const { byKey } = await loadDictionaryIndex(lang);
  const key = `${lemma}|${kind}`;
  const meta = byKey.get(key);
  const bucket = meta?.bucket ?? bucketOfWord(lemma);
  const shard = await loadEntryShard(lang, bucket);
  const raw = shard[key];
  if (!raw) return null;

  return {
    lemma,
    kind,
    gloss: meta?.gloss ?? '',
    tag: raw.t ?? meta?.tag ?? '',
    tables: expandEntryToTables(lang, lemma, raw),
    attested: raw.att,
    invariable: Boolean(raw.inv),
  };
}

/**
 * Resolve a lemma + optional preferred POS kind (e.g., clicked from a QuizCard lemma chip)
 * into a full ResolvedDictEntry, gracefully falling back across casing/POS/reverse lookup.
 */
export async function lookupWordEntry(
  lang: LanguageCode,
  lemma: string,
  preferredKind?: WordFormKind | DictKind
): Promise<ResolvedDictEntry | null> {
  const { rows, byKey } = await loadDictionaryIndex(lang);
  const normKind = preferredKind ? normalizeDictKind(preferredKind as WordFormKind) : undefined;

  // 1. Exact lemma + preferred kind
  if (normKind) {
    const exact = byKey.get(`${lemma}|${normKind}`) ?? byKey.get(`${lemma.toLowerCase()}|${normKind}`);
    if (exact) {
      return loadDictionaryEntry(lang, exact.lemma, exact.kind);
    }
  }

  // 2. Exact lemma with any kind (ranked by corpus frequency)
  const qLower = lemma.toLowerCase();
  const qFold = foldSearchText(lemma);
  const exactAny =
    rows.find((r) => r.lemma === lemma) ??
    rows.find((r) => r.lemma.toLowerCase() === qLower) ??
    rows.find((r) => r.folded === qFold);
  if (exactAny) {
    return loadDictionaryEntry(lang, exactAny.lemma, exactAny.kind);
  }

  // 3. Fallback: reverse lookup on the surface form
  const revShard = await loadReverseShard(lang, bucketOfWord(qFold));
  const revKeys = revShard[qFold] ?? [];
  for (const rk of revKeys) {
    const meta = byKey.get(rk);
    if (meta) {
      return loadDictionaryEntry(lang, meta.lemma, meta.kind);
    }
  }

  return null;
}
