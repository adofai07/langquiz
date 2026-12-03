import React, { useCallback, useEffect, useRef, useState } from 'react';
import { DIACRITIC_SHORTCUT_KEYS } from '../config/catalog';
import {
  cellMatchesSurface,
  DICT_KIND_LABELS,
  DICT_KINDS_BY_LANG,
  FEATURED_WORDS,
  loadDictionaryEntry,
  loadDictionaryIndex,
  lookupWordEntry,
  NOUN_GENDER_META,
  resolveEntryPosDisplay,
  resolveNounGenderTone,
  searchDictionary,
  type DictKind,
  type DictSearchHit,
  type NounGenderTone,
  type ResolvedDictEntry,
} from '../services/dictionaryLoader';
import type { LanguageOption, WordFormKind } from '../types/quiz';
import { PolishKeyboardBar } from './PolishKeyboardBar';

export interface WordsLookupTarget {
  lemma: string;
  kind?: WordFormKind | DictKind;
  highlightForm?: string;
  nonce: number;
}

interface WordsViewProps {
  language: LanguageOption;
  lookupTarget?: WordsLookupTarget | null;
  isActive?: boolean;
  onActiveGenderChange?: (gender: NounGenderTone | null) => void;
  onBackToQuiz: () => void;
}

export const WordsView: React.FC<WordsViewProps> = ({
  language,
  lookupTarget,
  isActive = true,
  onActiveGenderChange,
  onBackToQuiz,
}) => {
  const [query, setQuery] = useState('');
  const [kindFilter, setKindFilter] = useState<'all' | DictKind>('all');
  const [totalWords, setTotalWords] = useState<number | null>(null);
  const [indexError, setIndexError] = useState<string | null>(null);
  const [hits, setHits] = useState<DictSearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [activeHitIdx, setActiveHitIdx] = useState(0);

  const [entry, setEntry] = useState<ResolvedDictEntry | null>(null);
  const [siblingKinds, setSiblingKinds] = useState<DictKind[]>([]);
  const [highlightForm, setHighlightForm] = useState<string | undefined>(undefined);
  const [loadingEntry, setLoadingEntry] = useState(false);
  const [notFoundLemma, setNotFoundLemma] = useState<string | null>(null);

  const inputRef = useRef<HTMLInputElement | null>(null);
  const searchSeqRef = useRef(0);
  const entrySeqRef = useRef(0);
  const handledNonceRef = useRef<number | null>(null);

  const availableKinds = DICT_KINDS_BY_LANG[language.code];
  const featuredWords = FEATURED_WORDS[language.code];
  const activeGenderTone: NounGenderTone | null = entry
    ? resolveNounGenderTone(entry.kind, entry.tag)
    : null;

  useEffect(() => {
    onActiveGenderChange?.(activeGenderTone);
  }, [activeGenderTone, onActiveGenderChange]);

  // Preload the language's dictionary index and reset state on language change
  useEffect(() => {
    let cancelled = false;
    setQuery('');
    setKindFilter('all');
    setHits([]);
    setEntry(null);
    setSiblingKinds([]);
    setHighlightForm(undefined);
    setNotFoundLemma(null);
    setIndexError(null);
    setTotalWords(null);

    void loadDictionaryIndex(language.code)
      .then((idx) => {
        if (!cancelled) {
          setTotalWords(idx.rows.length);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setIndexError(err instanceof Error ? err.message : 'Unable to load dictionary.');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [language.code]);

  const loadSiblingKinds = useCallback(
    async (lemma: string, currentKind: DictKind) => {
      try {
        const { rows } = await loadDictionaryIndex(language.code);
        const targetLow = lemma.toLowerCase();
        const others = rows
          .filter((r) => r.lemma.toLowerCase() === targetLow && r.kind !== currentKind)
          .map((r) => r.kind);
        return Array.from(new Set(others));
      } catch {
        return [];
      }
    },
    [language.code]
  );

  const openEntry = useCallback(
    async (lemma: string, kind: DictKind, matchedSurface?: string) => {
      const seq = ++entrySeqRef.current;
      setLoadingEntry(true);
      setNotFoundLemma(null);
      try {
        const resolved = await loadDictionaryEntry(language.code, lemma, kind);
        if (entrySeqRef.current !== seq) return;
        if (resolved) {
          setEntry(resolved);
          setHighlightForm(matchedSurface);
          const siblings = await loadSiblingKinds(resolved.lemma, resolved.kind);
          if (entrySeqRef.current === seq) {
            setSiblingKinds(siblings);
          }
        } else {
          setEntry(null);
          setSiblingKinds([]);
          setNotFoundLemma(lemma);
        }
      } finally {
        if (entrySeqRef.current === seq) {
          setLoadingEntry(false);
        }
      }
    },
    [language.code, loadSiblingKinds]
  );

  // Handle direct lookup jumps from QuizCard lemma chips
  useEffect(() => {
    if (!lookupTarget) return;
    if (handledNonceRef.current === lookupTarget.nonce) return;
    handledNonceRef.current = lookupTarget.nonce;

    const seq = ++entrySeqRef.current;
    setLoadingEntry(true);
    setNotFoundLemma(null);
    setQuery(lookupTarget.lemma);
    setKindFilter('all');

    void lookupWordEntry(language.code, lookupTarget.lemma, lookupTarget.kind)
      .then(async (resolved) => {
        if (entrySeqRef.current !== seq) return;
        if (resolved) {
          setEntry(resolved);
          setHighlightForm(lookupTarget.highlightForm);
          const siblings = await loadSiblingKinds(resolved.lemma, resolved.kind);
          if (entrySeqRef.current === seq) {
            setSiblingKinds(siblings);
          }
        } else {
          setEntry(null);
          setSiblingKinds([]);
          setNotFoundLemma(lookupTarget.lemma);
        }
      })
      .finally(() => {
        if (entrySeqRef.current === seq) {
          setLoadingEntry(false);
        }
      });
  }, [language.code, lookupTarget, loadSiblingKinds]);

  // Autofocus search box when entering Words directly (without a Quiz chip jump)
  useEffect(() => {
    if (isActive && !lookupTarget) {
      window.setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [isActive, language.code, lookupTarget]);

  // Debounced search against index + reverse inflected-form shards
  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setHits([]);
      setSearching(false);
      setActiveHitIdx(0);
      return;
    }

    const seq = ++searchSeqRef.current;
    setSearching(true);
    const timer = window.setTimeout(() => {
      void searchDictionary(language.code, trimmed, kindFilter, 24)
        .then((results) => {
          if (searchSeqRef.current !== seq) return;
          setHits(results);
          setActiveHitIdx(0);
          setSearching(false);

          // Auto-open the top hit when it's an exact lemma, exact reverse inflected match, or sole match
          if (
            results.length > 0 &&
            (results[0].matchType === 'exact' ||
              results[0].matchType === 'inflected' ||
              results.length === 1)
          ) {
            const top = results[0];
            // Avoid clobbering a quiz-chip highlight if the exact same lemma+kind is already loaded
            setEntry((current) => {
              if (current && current.lemma === top.lemma && current.kind === top.kind) {
                if (top.matchedForm) setHighlightForm(top.matchedForm);
                return current;
              }
              void openEntry(top.lemma, top.kind, top.matchedForm);
              return current;
            });
          }
        })
        .catch(() => {
          if (searchSeqRef.current === seq) {
            setSearching(false);
          }
        });
    }, 90);

    return () => window.clearTimeout(timer);
  }, [language.code, query, kindFilter, openEntry]);

  const handleSelectHit = (hit: DictSearchHit) => {
    void openEntry(hit.lemma, hit.kind, hit.matchedForm);
  };

  const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    // Shortcut keys (1-9, plus 0, -, =, [, ], ; for Czech) insert diacritics directly, matching QuizCard
    if (!e.ctrlKey && !e.metaKey && !e.altKey) {
      const shortcutIdx = (DIACRITIC_SHORTCUT_KEYS as readonly string[]).indexOf(e.key);
      if (shortcutIdx !== -1 && shortcutIdx < language.diacritics.length) {
        e.preventDefault();
        handleInsertDiacritic(language.diacritics[shortcutIdx]);
        return;
      }
    }

    if (e.key === 'ArrowDown' && hits.length > 0) {
      e.preventDefault();
      setActiveHitIdx((prev) => (prev + 1) % hits.length);
    } else if (e.key === 'ArrowUp' && hits.length > 0) {
      e.preventDefault();
      setActiveHitIdx((prev) => (prev - 1 + hits.length) % hits.length);
    } else if (e.key === 'Enter' && hits.length > 0) {
      e.preventDefault();
      const hit = hits[activeHitIdx] ?? hits[0];
      if (hit) handleSelectHit(hit);
    } else if (e.key === 'Escape' && query) {
      e.preventDefault();
      setQuery('');
      setHits([]);
    }
  };

  const handleInsertDiacritic = (char: string) => {
    const el = inputRef.current;
    if (!el) {
      setQuery((q) => q + char);
      return;
    }
    const start = el.selectionStart ?? query.length;
    const end = el.selectionEnd ?? query.length;
    const next = query.slice(0, start) + char + query.slice(end);
    setQuery(next);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start + char.length, start + char.length);
    });
  };

  return (
    <section
      className="study-view words-view"
      data-gender={activeGenderTone ?? undefined}
      aria-label={`${language.name} word forms dictionary`}
    >
      <div className="quiz-top-bar">
        <span className="study-kicker tabular">
          {language.name} · {language.nativeName}
          {totalWords !== null ? ` · ${totalWords.toLocaleString()} words` : ''}
        </span>
        <button type="button" className="skip-link" onClick={onBackToQuiz}>
          Back to Quiz →
        </button>
      </div>

      <div className="study-grid">
        {/* Header & Search Controls */}
        <div className="study-head words-head">
          <div>
            <h1 className="study-title">{language.name} Word Forms</h1>
            <p className="study-subtitle">
              Look up any base lemma, inflected form (diacritics optional), or English meaning to inspect every form.
            </p>
          </div>

          <div className="words-search-box">
            <input
              ref={inputRef}
              type="search"
              className="words-search-input"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleSearchKeyDown}
              placeholder={`Search ${language.name} word, inflected form, or English meaning…`}
              aria-label={`Search ${language.name} dictionary`}
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
            />
            {query && (
              <button
                type="button"
                className="words-search-clear"
                onClick={() => {
                  setQuery('');
                  setHits([]);
                  inputRef.current?.focus();
                }}
                aria-label="Clear search"
              >
                ×
              </button>
            )}
          </div>

          <PolishKeyboardBar
            diacritics={language.diacritics}
            disabled={false}
            onInsert={handleInsertDiacritic}
          />
        </div>

        {/* POS Category Filter Bar */}
        <div className="study-cat-bar" role="group" aria-label="Part of speech filter">
          <button
            type="button"
            className="study-cat-btn"
            aria-pressed={kindFilter === 'all'}
            onClick={() => setKindFilter('all')}
          >
            All
          </button>
          {availableKinds.map((k) => (
            <button
              key={k}
              type="button"
              className="study-cat-btn"
              aria-pressed={kindFilter === k}
              onClick={() => setKindFilter(k)}
            >
              {DICT_KIND_LABELS[k].plural}
            </button>
          ))}
        </div>

        {/* Quick-Start Common Words when search is empty, OR Live Search Hits */}
        {!query.trim() ? (
          <div className="words-featured-bar">
            <span className="words-featured-label tabular">Common words</span>
            <div className="words-featured-list">
              {featuredWords.map((fw) => {
                const isSelected = entry?.lemma === fw.lemma && entry?.kind === fw.kind;
                return (
                  <button
                    key={`${fw.lemma}|${fw.kind}`}
                    type="button"
                    className="study-pill words-featured-pill"
                    data-gender={fw.gender ?? undefined}
                    aria-pressed={isSelected}
                    title={fw.gender ? NOUN_GENDER_META[fw.gender].label : undefined}
                    onClick={() => {
                      void openEntry(fw.lemma, fw.kind);
                    }}
                  >
                    <span lang={language.code}>{fw.lemma}</span>
                    <span className="study-pill-num tabular">
                      {DICT_KIND_LABELS[fw.kind].shortTag}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        ) : (
          <div className="words-results-bar" role="region" aria-label="Search results">
            {indexError ? (
              <p className="words-status-msg" role="alert">
                {indexError}
              </p>
            ) : searching && hits.length === 0 ? (
              <p className="words-status-msg">Searching…</p>
            ) : hits.length === 0 ? (
              <p className="words-status-msg">
                No {language.name} word matched “{query.trim()}”. Try a simpler form or clear the category filter.
              </p>
            ) : (
              <ul className="words-hits" role="listbox" aria-label="Matching words">
                {hits.map((hit, idx) => {
                  const isSelected = entry?.lemma === hit.lemma && entry?.kind === hit.kind;
                  const isCursor = idx === activeHitIdx;
                  const hitGender = resolveNounGenderTone(hit.kind, hit.tag);
                  const hitPos = resolveEntryPosDisplay(hit.kind, hit.tag);
                  return (
                    <li key={`${hit.lemma}|${hit.kind}`}>
                      <button
                        type="button"
                        role="option"
                        aria-selected={isSelected}
                        data-gender={hitGender ?? undefined}
                        className={`words-hit-btn${isSelected ? ' words-hit-btn--selected' : ''}${
                          isCursor ? ' words-hit-btn--cursor' : ''
                        }`}
                        onClick={() => handleSelectHit(hit)}
                      >
                        <span className="words-hit-lemma" lang={language.code}>
                          {hit.lemma}
                        </span>
                        <span className="words-hit-kind tabular">
                          {hitPos.shortTag}
                        </span>
                        {hit.tag && (
                          <span
                            className={`words-hit-tag tabular${
                              hitGender ? ' words-hit-tag--gender' : ''
                            }`}
                          >
                            {hit.tag}
                          </span>
                        )}
                        {hit.gloss && (
                          <span className="words-hit-gloss" lang="en">
                            {hit.gloss}
                          </span>
                        )}
                        {hit.matchType === 'inflected' && hit.matchedForm && (
                          <span className="words-hit-inflected" lang={language.code}>
                            ← {hit.matchedForm}
                          </span>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}

        {/* Selected Entry Inflection Tables */}
        {loadingEntry && !entry && (
          <div className="words-empty-panel">Loading paradigm…</div>
        )}

        {!loadingEntry && notFoundLemma && !entry && (
          <div className="words-empty-panel">
            No full inflection entry found for “{notFoundLemma}” in the {language.name} corpus dictionary.
          </div>
        )}

        {entry && (() => {
          const entryPos = resolveEntryPosDisplay(entry.kind, entry.tag);
          return (
          <div className="words-entry" aria-live="polite">
            {/* 01 / WORD HEAD */}
            <div className="grid-row words-entry-head-row">
              <div className="grid-label tabular">
                <span className="grid-label-num">01</span>
                <span>{entryPos.label}</span>
              </div>
              <div className="grid-value words-entry-head">
                <div className="words-headword-line">
                  <h2 className="words-headword" lang={language.code}>
                    {entry.lemma}
                  </h2>
                  <span className="words-pos-badge tabular">
                    {entryPos.label}
                  </span>
                  {entry.tag && (
                    <span
                      className={`words-gram-tag tabular${
                        activeGenderTone ? ' words-gram-tag--gender' : ''
                      }`}
                      title={activeGenderTone ? NOUN_GENDER_META[activeGenderTone].label : undefined}
                    >
                      {entry.tag}
                    </span>
                  )}
                </div>

                {entry.gloss && (
                  <p className="words-gloss" lang="en">
                    {entry.gloss}
                  </p>
                )}

                {(highlightForm || siblingKinds.length > 0) && (
                  <div className="words-meta-actions">
                    {highlightForm && (
                      <span className="words-match-pill">
                        <span>Matched form:</span>
                        <strong lang={language.code}>{highlightForm}</strong>
                        <button
                          type="button"
                          className="words-match-clear"
                          onClick={() => setHighlightForm(undefined)}
                          aria-label="Clear highlighted form"
                        >
                          ×
                        </button>
                      </span>
                    )}
                    {siblingKinds.map((sk) => (
                      <button
                        key={sk}
                        type="button"
                        className="words-sibling-btn"
                        onClick={() => void openEntry(entry.lemma, sk, highlightForm)}
                      >
                        Also as {DICT_KIND_LABELS[sk].label.toLowerCase()} →
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* 02+ / PARADIGM TABLES */}
            {entry.tables.map((tbl, tIdx) => {
              const rowNum = String(tIdx + 2).padStart(2, '0');
              return (
                <div key={`${tbl.title}-${tIdx}`} className="grid-row study-section">
                  <div className="grid-label tabular">
                    <span className="grid-label-num">{rowNum}</span>
                    <span>{tbl.title}</span>
                  </div>

                  <div className="grid-value study-section-body">
                    {tbl.subtitle && <p className="grammar-table-caption">{tbl.subtitle}</p>}
                    <div className="grammar-table-wrap">
                      <table className="grammar-table dict-table">
                        <thead>
                          <tr>
                            {tbl.headers.map((h, hIdx) => (
                              <th key={hIdx} scope="col">
                                {h}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {tbl.rows.map((row, rIdx) => (
                            <tr key={rIdx}>
                              {row.map((cell, cIdx) => {
                                const isMatch =
                                  cIdx > 0 &&
                                  Boolean(highlightForm) &&
                                  cellMatchesSurface(cell, highlightForm!);
                                const cellClass =
                                  cIdx === 0
                                    ? 'grammar-col-lead'
                                    : isMatch
                                      ? 'dict-cell--match'
                                      : undefined;
                                return (
                                  <td
                                    key={cIdx}
                                    className={cellClass}
                                    lang={cIdx > 0 ? language.code : undefined}
                                  >
                                    {cell}
                                  </td>
                                );
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              );
            })}

            {/* Invariable Note (particles, conjunctions, invariable adverbs & prepositions) */}
            {entry.invariable && entry.tables.length === 0 && (
              <div className="grid-row study-section">
                <div className="grid-label tabular">
                  <span className="grid-label-num">02</span>
                  <span>Form</span>
                </div>
                <div className="grid-value study-section-body">
                  <p className="words-invariable-note">
                    <strong>Invariable</strong> — this word does not change form for case, gender, number, or tense.
                  </p>
                </div>
              </div>
            )}

            {/* Attested Corpus Forms Fallback */}
            {entry.tables.length === 0 && !entry.invariable && entry.attested && entry.attested.length > 0 && (
              <div className="grid-row study-section">
                <div className="grid-label tabular">
                  <span className="grid-label-num">02</span>
                  <span>Corpus Forms</span>
                </div>
                <div className="grid-value study-section-body">
                  <p className="study-summary">
                    Forms attested across the {language.name} corpora:
                  </p>
                  <div className="words-attested-list">
                    {entry.attested.map((form) => {
                      const isMatch = Boolean(highlightForm && cellMatchesSurface(form, highlightForm));
                      return (
                        <span
                          key={form}
                          className={`words-attested-chip${isMatch ? ' words-attested-chip--match' : ''}`}
                          lang={language.code}
                        >
                          {form}
                        </span>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}
          </div>
          );
        })()}
      </div>
    </section>
  );
};
