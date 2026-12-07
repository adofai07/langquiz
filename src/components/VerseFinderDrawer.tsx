import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  cleanOriginalStrayQuotes,
  cleanStrayQuotes,
  filterSpansByForms,
  formatBookSelectorLabel,
  getBookChapters,
  loadBookMergedItems,
  searchCorpusItems,
  type CorpusSearchHit,
  type MergedCorpusItem,
  type ParsedReference,
} from '../services/corpusLoader';
import { foldSearchText } from '../services/dictionaryLoader';
import type {
  CorpusBookMeta,
  CorpusManifest,
  CorpusOption,
  EnabledWordForms,
  LanguageCode,
  QuizQuestion,
} from '../types/quiz';

interface VerseFinderDrawerProps {
  open: boolean;
  corpus: CorpusOption;
  languageCode: LanguageCode;
  manifest: CorpusManifest | null;
  currentQuestion: QuizQuestion | null;
  wordForms: EnabledWordForms;
  includeBaseForms: boolean;
  onSelectVerse: (bookId: string, chapter: number, verse: number) => void;
  onClose: () => void;
}

function highlightFoldedMatch(text: string, rawQuery: string): React.ReactNode {
  const foldedQ = foldSearchText(rawQuery);
  if (foldedQ.length < 2) return text;

  // Map each character of `text` to its folded slice so ł/ß/œ/accents highlight accurately
  const foldedChars: string[] = [];
  const origIndices: number[] = [];
  for (let i = 0; i < text.length; i += 1) {
    const f = foldSearchText(text[i]);
    if (!f) {
      // Whitespace or combining mark collapsed by trim() inside foldSearchText
      foldedChars.push(text[i].toLowerCase());
      origIndices.push(i);
    } else {
      for (let j = 0; j < f.length; j += 1) {
        foldedChars.push(f[j]);
        origIndices.push(i);
      }
    }
  }
  const foldedText = foldedChars.join('');
  const matchStart = foldedText.indexOf(foldedQ);
  if (matchStart === -1) return text;

  const origStart = origIndices[matchStart];
  const origEnd = origIndices[matchStart + foldedQ.length - 1] + 1;
  return (
    <>
      {text.slice(0, origStart)}
      <mark className="finder-mark">{text.slice(origStart, origEnd)}</mark>
      {text.slice(origEnd)}
    </>
  );
}

function formatVerseNum(chapter: number, vStart: number, vEnd: number): string {
  return vStart === vEnd ? `${chapter}:${vStart}` : `${chapter}:${vStart}–${vEnd}`;
}

export const VerseFinderDrawer: React.FC<VerseFinderDrawerProps> = ({
  open,
  corpus,
  languageCode,
  manifest,
  currentQuestion,
  wordForms,
  includeBaseForms,
  onSelectVerse,
  onClose,
}) => {
  const isSentenceCorpus = (manifest?.unit ?? corpus.unit) === 'sentence';
  const unitSingular = isSentenceCorpus ? 'passage' : 'verse';
  const unitPlural = isSentenceCorpus ? 'passages' : 'verses';

  const [query, setQuery] = useState('');
  const [scope, setScope] = useState<'corpus' | 'book'>('corpus');
  const [selectedBookId, setSelectedBookId] = useState<string>('');
  const [selectedChapter, setSelectedChapter] = useState<number>(1);
  const [verseJump, setVerseJump] = useState<string>('');
  const [jumpNotice, setJumpNotice] = useState<string | null>(null);

  // Browse state for selected book
  const [bookItems, setBookItems] = useState<MergedCorpusItem[]>([]);
  const [loadingBook, setLoadingBook] = useState<boolean>(false);

  // Search state
  const [searchHits, setSearchHits] = useState<CorpusSearchHit[]>([]);
  const [parsedRef, setParsedRef] = useState<ParsedReference | null>(null);
  const [searching, setSearching] = useState<boolean>(false);
  const [searchTruncated, setSearchTruncated] = useState<boolean>(false);
  const [scanProgress, setScanProgress] = useState<{ scanned: number; total: number } | null>(null);
  const [activeHitIdx, setActiveHitIdx] = useState<number>(0);

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const currentItemRef = useRef<HTMLButtonElement | null>(null);

  // Reset & sync to active question whenever the drawer opens
  useEffect(() => {
    if (!open) return;
    const defaultBookId = currentQuestion?.bookId ?? manifest?.books[0]?.id ?? '';
    setSelectedBookId(defaultBookId);
    setSelectedChapter(currentQuestion?.chapter ?? 1);
    setQuery('');
    setVerseJump('');
    setJumpNotice(null);
    setSearchHits([]);
    setParsedRef(null);
    setSearchTruncated(false);
    setScanProgress(null);
    setActiveHitIdx(0);

    const timer = window.setTimeout(() => {
      searchInputRef.current?.focus();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [open, corpus.id, currentQuestion?.bookId, currentQuestion?.chapter, manifest]);

  // Close on Escape
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  const selectedBook: CorpusBookMeta | undefined = useMemo(() => {
    if (!manifest) return undefined;
    return manifest.books.find((b) => b.id === selectedBookId) ?? manifest.books[0];
  }, [manifest, selectedBookId]);

  // Load merged items for the currently selected book (for Browse mode & chapter list)
  useEffect(() => {
    if (!open || !selectedBook) return;
    let cancelled = false;
    setLoadingBook(true);

    void loadBookMergedItems(corpus.manifestUrl, selectedBook)
      .then((items) => {
        if (cancelled) return;
        setBookItems(items);
        const chapters = getBookChapters(items);
        if (chapters.length > 0 && !chapters.includes(selectedChapter)) {
          setSelectedChapter(chapters[0]);
        }
      })
      .catch(() => {
        if (!cancelled) setBookItems([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingBook(false);
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, corpus.manifestUrl, selectedBook?.id]);

  const chapters = useMemo(() => getBookChapters(bookItems), [bookItems]);

  const chapterItems = useMemo(() => {
    if (chapters.length <= 1) return bookItems;
    return bookItems.filter((it) => it.c === selectedChapter);
  }, [bookItems, chapters.length, selectedChapter]);

  // Scroll the active verse into view when browsing its book/chapter
  useEffect(() => {
    if (!open || query.trim() !== '' || loadingBook) return;
    const el = currentItemRef.current;
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ block: 'nearest' });
    }
  }, [open, query, loadingBook, selectedBookId, selectedChapter]);

  // Debounced reference / text / lemma search
  useEffect(() => {
    if (!open || !manifest) return;
    const trimmed = query.trim();
    if (!trimmed) {
      setSearchHits([]);
      setParsedRef(null);
      setSearching(false);
      setSearchTruncated(false);
      setScanProgress(null);
      setActiveHitIdx(0);
      return;
    }

    const controller = new AbortController();
    setSearching(true);
    setActiveHitIdx(0);

    const delay = /\d/.test(trimmed) ? 60 : 180;
    const timer = window.setTimeout(() => {
      void searchCorpusItems({
        manifestUrl: corpus.manifestUrl,
        query: trimmed,
        scope,
        currentBookId: selectedBook?.id ?? currentQuestion?.bookId,
        wordForms,
        includeBaseForms,
        maxResults: 60,
        signal: controller.signal,
        onProgress: (partialHits, scanned, total) => {
          if (controller.signal.aborted) return;
          setSearchHits(partialHits);
          setScanProgress({ scanned, total });
        },
      })
        .then((res) => {
          if (controller.signal.aborted) return;
          setSearchHits(res.hits);
          setParsedRef(res.parsedRef);
          setSearchTruncated(res.truncated);
          setScanProgress({ scanned: res.scannedBooks, total: res.totalBooks });
          setSearching(false);
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setSearching(false);
          }
        });
    }, delay);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [
    open,
    manifest,
    query,
    scope,
    corpus.manifestUrl,
    selectedBook?.id,
    currentQuestion?.bookId,
    wordForms,
    includeBaseForms,
  ]);

  if (!open) return null;

  const isSearchingMode = query.trim().length > 0;
  const trimmedQuery = query.trim();

  const handleChooseHit = (bookId: string, chapter: number, verse: number) => {
    onSelectVerse(bookId, chapter, verse);
    onClose();
  };

  const handleDirectVerseJump = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBook) return;
    const targetNum = Number(verseJump.trim());
    if (!Number.isInteger(targetNum) || targetNum <= 0) {
      setJumpNotice(`Enter a valid ${isSentenceCorpus ? 'sentence' : 'verse'} number.`);
      return;
    }
    const found = chapterItems.find((it) => it.vStart <= targetNum && targetNum <= it.vEnd);
    if (!found) {
      const maxV = chapterItems[chapterItems.length - 1]?.vEnd ?? 0;
      setJumpNotice(
        maxV > 0
          ? `${isSentenceCorpus ? 'Sentence' : 'Verse'} ${targetNum} not found (1–${maxV}).`
          : `No ${unitPlural} loaded for this selection.`
      );
      return;
    }
    setJumpNotice(null);
    handleChooseHit(selectedBook.id, found.c, found.vStart);
  };

  const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!isSearchingMode || searchHits.length === 0) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveHitIdx((idx) => (idx + 1) % searchHits.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveHitIdx((idx) => (idx - 1 + searchHits.length) % searchHits.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const chosen = searchHits[activeHitIdx] ?? searchHits[0];
      if (chosen) {
        handleChooseHit(chosen.book.id, chosen.chapter, chosen.verse);
      }
    }
  };

  const renderMatchTag = (field: CorpusSearchHit['matchField']) => {
    if (field === 'ref') return 'REF';
    if (field === 'original') return languageCode.toUpperCase();
    if (field === 'translation') return 'EN';
    return 'LEMMA';
  };

  const formatBookShort = (b: CorpusBookMeta): string => {
    const nat = b.nativeName ?? b.plName ?? b.enName;
    if (isSentenceCorpus) {
      const parts = nat.split('·').map((p) => p.trim());
      return parts.length > 1 ? parts[parts.length - 1] : nat;
    }
    return nat === b.enName ? nat : `${nat} (${b.enName})`;
  };

  const missingRefLabel =
    parsedRef && parsedRef.chapter !== undefined
      ? `${parsedRef.book.nativeName ?? parsedRef.book.enName} ${parsedRef.chapter}${
          parsedRef.verse !== undefined ? `:${parsedRef.verse}` : ''
        }`
      : null;

  return (
    <div
      className="drawer-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        id="verse-finder-drawer"
        className="settings-drawer finder-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={isSentenceCorpus ? 'Find passage' : 'Find verse'}
      >
        <div className="drawer-head">
          <div className="finder-head-meta">
            <h2 className="drawer-title">
              {isSentenceCorpus ? 'Find Passage' : 'Find Verse'}
            </h2>
            <span className="finder-head-sub tabular">
              {corpus.shortLabel}
              {manifest ? ` · ${manifest.books.length} ${isSentenceCorpus ? 'chapters' : 'books'}` : ''}
            </span>
          </div>
          <button
            type="button"
            className="drawer-close"
            onClick={onClose}
            aria-label={isSentenceCorpus ? 'Close passage finder' : 'Close verse finder'}
          >
            ×
          </button>
        </div>

        {/* 01 / QUICK JUMP OR SEARCH */}
        <section className="drawer-section finder-search-section">
          <div className="drawer-section-head">
            <label htmlFor="verse-finder-input" className="drawer-section-label tabular">
              <span>01</span>Jump or Search
            </label>
            <span className="finder-shortcut-hint tabular" aria-hidden="true">
              ↵ open · Esc close
            </span>
          </div>

          <div className="words-search-box">
            <input
              ref={searchInputRef}
              id="verse-finder-input"
              type="search"
              className="words-search-input finder-search-input"
              value={query}
              placeholder={
                isSentenceCorpus
                  ? 'Chapter:sentence (e.g. 3:12) or word / English…'
                  : 'Reference (e.g. Gen 3:13, Ps 23) or word / English…'
              }
              aria-label={
                isSentenceCorpus
                  ? 'Search passage by reference, original text, or English'
                  : 'Search verse by reference, original text, or English'
              }
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleSearchKeyDown}
            />
            {query && (
              <button
                type="button"
                className="words-search-clear"
                aria-label="Clear search"
                onClick={() => {
                  setQuery('');
                  searchInputRef.current?.focus();
                }}
              >
                ×
              </button>
            )}
          </div>

          {isSearchingMode && !parsedRef && (
            <div className="finder-scope-row">
              <div className="segmented finder-scope-toggle" role="group" aria-label="Search scope">
                <button
                  type="button"
                  className="segment-btn"
                  aria-pressed={scope === 'corpus'}
                  onClick={() => setScope('corpus')}
                >
                  Entire corpus
                </button>
                <button
                  type="button"
                  className="segment-btn"
                  aria-pressed={scope === 'book'}
                  onClick={() => setScope('book')}
                >
                  {isSentenceCorpus ? 'This chapter' : 'This book'}
                </button>
              </div>
            </div>
          )}
        </section>

        {/* 02 / BROWSE BY BOOK · CHAPTER · VERSE */}
        {!isSearchingMode && manifest && (
          <section className="drawer-section finder-browse-section">
            <div className="drawer-section-head">
              <span className="drawer-section-label tabular">
                <span>02</span>Browse {isSentenceCorpus ? 'Chapter' : 'Book & Chapter'}
              </span>
            </div>

            <div className="finder-pickers">
              <label className="finder-picker-field finder-picker-field--book">
                <span className="finder-field-label">
                  {isSentenceCorpus ? 'Chapter' : 'Book'}
                </span>
                <select
                  aria-label={isSentenceCorpus ? 'Select chapter' : 'Select book'}
                  className="swiss-select finder-select"
                  value={selectedBook?.id ?? ''}
                  onChange={(e) => {
                    setSelectedBookId(e.target.value);
                    setSelectedChapter(1);
                    setVerseJump('');
                    setJumpNotice(null);
                  }}
                >
                  {manifest.books.map((b) => (
                    <option key={b.id} value={b.id}>
                      {formatBookSelectorLabel(b, isSentenceCorpus)}
                    </option>
                  ))}
                </select>
              </label>

              <div className="finder-picker-subrow">
                {chapters.length > 1 && (
                  <label className="finder-picker-field">
                    <span className="finder-field-label">Chapter</span>
                    <select
                      aria-label="Select chapter"
                      className="swiss-select finder-select tabular"
                      value={selectedChapter}
                      onChange={(e) => {
                        setSelectedChapter(Number(e.target.value));
                        setVerseJump('');
                        setJumpNotice(null);
                      }}
                    >
                      {chapters.map((ch) => (
                        <option key={ch} value={ch}>
                          Ch. {ch}
                        </option>
                      ))}
                    </select>
                  </label>
                )}

                <form className="finder-jump-form" onSubmit={handleDirectVerseJump}>
                  <label className="finder-picker-field finder-picker-field--jump">
                    <span className="finder-field-label">
                      {isSentenceCorpus ? 'Sentence #' : 'Verse #'}
                    </span>
                    <div className="finder-jump-row">
                      <input
                        type="text"
                        inputMode="numeric"
                        pattern="[0-9]*"
                        className="finder-jump-input tabular"
                        placeholder={
                          chapterItems.length > 0
                            ? `1–${chapterItems[chapterItems.length - 1].vEnd}`
                            : '1'
                        }
                        aria-label={isSentenceCorpus ? 'Jump to sentence number' : 'Jump to verse number'}
                        value={verseJump}
                        onChange={(e) => {
                          setVerseJump(e.target.value.replace(/[^0-9]/g, ''));
                          setJumpNotice(null);
                        }}
                      />
                      <button type="submit" className="btn btn--primary finder-jump-btn">
                        Go
                      </button>
                    </div>
                  </label>
                </form>
              </div>

              {jumpNotice && (
                <p className="finder-notice" role="status">
                  {jumpNotice}
                </p>
              )}
            </div>
          </section>
        )}

        {/* 03 / RESULTS OR CHAPTER VERSES LIST */}
        <section className="finder-results-section" aria-live="polite">
          <div className="finder-results-head tabular">
            <span className="drawer-section-label">
              <span>{isSearchingMode ? '02' : '03'}</span>
              {isSearchingMode
                ? 'Matches'
                : isSentenceCorpus
                  ? 'Passages'
                  : `Chapter ${selectedChapter}`}
            </span>
            <span className="finder-results-count">
              {isSearchingMode ? (
                searching && scanProgress ? (
                  `Scanning ${scanProgress.scanned}/${scanProgress.total}… (${searchHits.length})`
                ) : searching ? (
                  'Searching…'
                ) : (
                  `${searchHits.length}${searchTruncated ? '+' : ''} ${
                    searchHits.length === 1 ? 'match' : 'matches'
                  }`
                )
              ) : loadingBook ? (
                'Loading…'
              ) : (
                `${chapterItems.length} ${chapterItems.length === 1 ? unitSingular : unitPlural}`
              )}
            </span>
          </div>

          <div className="finder-list-scroll">
            {isSearchingMode ? (
              searchHits.length > 0 ? (
                <ul className="finder-list" role="listbox" aria-label="Search results">
                  {searchHits.map((hit, idx) => {
                    const isCurrent =
                      currentQuestion?.bookId === hit.book.id &&
                      currentQuestion.chapter === hit.chapter &&
                      currentQuestion.verse === hit.verse;
                    const isCursor = idx === activeHitIdx;
                    const refLabel = formatVerseNum(hit.chapter, hit.verse, hit.verseEnd);

                    return (
                      <li key={`${hit.book.id}:${hit.chapter}:${hit.verse}-${hit.verseEnd}`}>
                        <button
                          type="button"
                          role="option"
                          aria-selected={isCursor}
                          className={`finder-item${isCurrent ? ' finder-item--current' : ''}${
                            isCursor ? ' finder-item--cursor' : ''
                          }`}
                          onClick={() => handleChooseHit(hit.book.id, hit.chapter, hit.verse)}
                        >
                          <div className="finder-item-top tabular">
                            <span className="finder-item-ref">
                              <span className="finder-item-book">{formatBookShort(hit.book)}</span>{' '}
                              <strong>{refLabel}</strong>
                            </span>
                            <span className="finder-item-badges">
                              {isCurrent && <span className="finder-badge finder-badge--cur">Current</span>}
                              <span className="finder-badge">{renderMatchTag(hit.matchField)}</span>
                              <span className="finder-item-blanks">
                                {hit.blankCount} {hit.blankCount === 1 ? 'blank' : 'blanks'}
                              </span>
                            </span>
                          </div>
                          <p className="finder-item-orig" lang={languageCode}>
                            {hit.matchField === 'original'
                              ? highlightFoldedMatch(hit.original, trimmedQuery)
                              : hit.original}
                          </p>
                          {hit.translation && (
                            <p className="finder-item-trans" lang="en">
                              {hit.matchField === 'translation'
                                ? highlightFoldedMatch(hit.translation, trimmedQuery)
                                : hit.translation}
                            </p>
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              ) : !searching ? (
                <div className="finder-empty">
                  {missingRefLabel ? (
                    <p>{missingRefLabel} was not found in this corpus.</p>
                  ) : foldSearchText(trimmedQuery).length < 2 ? (
                    <p>
                      Type a reference (e.g. {isSentenceCorpus ? '3:12' : 'Gen 3:13'}) or at least
                      2 letters to search.
                    </p>
                  ) : (
                    <>
                      <p>
                        No {unitPlural} matching “{trimmedQuery}” in{' '}
                        {scope === 'book'
                          ? isSentenceCorpus
                            ? 'this chapter'
                            : 'this book'
                          : 'this corpus'}
                        .
                      </p>
                      {scope === 'book' && (
                        <button
                          type="button"
                          className="text-link"
                          onClick={() => setScope('corpus')}
                        >
                          Search entire corpus
                        </button>
                      )}
                    </>
                  )}
                </div>
              ) : null
            ) : loadingBook ? (
              <div className="finder-empty">
                <p>Loading {isSentenceCorpus ? 'chapter' : 'book'}…</p>
              </div>
            ) : chapterItems.length > 0 && selectedBook ? (
              <ul className="finder-list" aria-label={isSentenceCorpus ? 'Passages' : 'Verses'}>
                {chapterItems.map((item) => {
                  const isCurrent =
                    currentQuestion?.bookId === selectedBook.id &&
                    currentQuestion.chapter === item.c &&
                    currentQuestion.verse === item.vStart;
                  const cleaned = cleanOriginalStrayQuotes(item.o, item.m);
                  const blankCount = filterSpansByForms(
                    cleaned.spans,
                    wordForms,
                    includeBaseForms
                  ).length;
                  const refLabel = formatVerseNum(item.c, item.vStart, item.vEnd);

                  return (
                    <li key={`${item.c}:${item.vStart}-${item.vEnd}`}>
                      <button
                        ref={isCurrent ? currentItemRef : undefined}
                        type="button"
                        className={`finder-item${isCurrent ? ' finder-item--current' : ''}`}
                        onClick={() => handleChooseHit(selectedBook.id, item.c, item.vStart)}
                      >
                        <div className="finder-item-top tabular">
                          <span className="finder-item-ref">
                            <strong>{refLabel}</strong>
                          </span>
                          <span className="finder-item-badges">
                            {isCurrent && <span className="finder-badge finder-badge--cur">Current</span>}
                            <span className="finder-item-blanks">
                              {blankCount} {blankCount === 1 ? 'blank' : 'blanks'}
                            </span>
                          </span>
                        </div>
                        <p className="finder-item-orig" lang={languageCode}>
                          {cleaned.original}
                        </p>
                        {item.t && (
                          <p className="finder-item-trans" lang="en">
                            {cleanStrayQuotes(item.t)}
                          </p>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <div className="finder-empty">
                <p>No {unitPlural} available in this selection.</p>
              </div>
            )}
          </div>
        </section>
      </aside>
    </div>
  );
};
