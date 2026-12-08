import React, { useEffect } from 'react';
import {
  ALLO_AXIS_LIMITS,
  buildFontVariationSettings,
  clampAxisWeight,
  DEFAULT_FONT_AXES,
  formatTracking,
  OPSZ_PRESETS,
  ROND_PRESETS,
  TRACKING_PRESETS,
} from '../config/alloAxes';
import { CORPORA, getCorpusOption, getLanguageOption, LANGUAGES } from '../config/catalog';
import {
  VERB_RANGE_MAX,
  VERB_RANGE_MIN,
  VERSE_RANGE_MAX,
  VERSE_RANGE_MIN,
  WORD_FORM_META,
  type AlloFontAxes,
  type AppSettings,
  type CorpusManifest,
  type DiacriticMode,
  type GlossMode,
  type LanguageCode,
  type ThemeMode,
  type WordFormKind,
} from '../types/quiz';
import { DualRangeSlider } from './DualRangeSlider';
import { SwissSelect } from './SwissSelect';

interface SettingsDrawerProps {
  open: boolean;
  settings: AppSettings;
  manifest: CorpusManifest | null;
  onChange: (next: AppSettings) => void;
  onLoadExample: () => void;
  onOpenFinder?: () => void;
  onClose: () => void;
}

export const SettingsDrawer: React.FC<SettingsDrawerProps> = ({
  open,
  settings,
  manifest,
  onChange,
  onLoadExample,
  onOpenFinder,
  onClose,
}) => {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const updateAxes = (patch: Partial<AlloFontAxes>) => {
    onChange({
      ...settings,
      fontAxes: {
        ...settings.fontAxes,
        ...patch,
      },
    });
  };

  const { fontAxes } = settings;
  const activeLanguage = getLanguageOption(settings.language);
  const activeCorpus = getCorpusOption(settings.corpusId);
  const isSentenceCorpus = (manifest?.unit ?? activeCorpus.unit) === 'sentence';
  const exampleLabel = activeCorpus.exampleRef?.label ?? 'Gen 3:13';
  const activeWordForms = settings.wordFormsByLang[settings.language];
  const langCategories = WORD_FORM_META.filter((m) =>
    activeLanguage.wordFormCategories.includes(m.kind)
  );
  const availableCorpora = CORPORA.filter((c) => c.language === settings.language);
  const specimenStyle: React.CSSProperties = {
    fontWeight: clampAxisWeight(fontAxes.wght),
    fontVariationSettings: buildFontVariationSettings(fontAxes),
    fontOpticalSizing: fontAxes.opszAuto ? 'auto' : 'none',
    letterSpacing: `${fontAxes.tracking.toFixed(3)}em`,
  };

  const checkedLangCount = activeLanguage.wordFormCategories.filter(
    (k) => activeWordForms[k]
  ).length;

  const toggleWordForm = (kind: WordFormKind) => {
    const nextVal = !activeWordForms[kind];
    // Prevent disabling the last remaining checked category for this language
    if (!nextVal && checkedLangCount <= 1) {
      return;
    }
    onChange({
      ...settings,
      wordFormsByLang: {
        ...settings.wordFormsByLang,
        [settings.language]: {
          ...activeWordForms,
          [kind]: nextVal,
        },
      },
    });
  };

  const verbsOnly = activeWordForms.v && checkedLangCount === 1;

  return (
    <div
      className="drawer-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        id="settings-drawer"
        className="settings-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Settings"
      >
        <div className="drawer-head">
          <h2 className="drawer-title">Settings</h2>
          <button
            type="button"
            className="drawer-close"
            onClick={onClose}
            aria-label="Close settings"
          >
            ×
          </button>
        </div>

        {/* 01 / LANGUAGE */}
        <section className="drawer-section">
          <div className="drawer-section-head">
            <label htmlFor="language-select" className="drawer-section-label tabular">
              <span>01</span>Language
            </label>
          </div>
          <SwissSelect
            id="language-select"
            ariaLabel="Language"
            value={settings.language}
            options={LANGUAGES.map((lang) => ({
              value: lang.code,
              label: `${lang.name} — ${lang.nativeName}`,
            }))}
            onChange={(nextLang) => {
              const lang = nextLang as LanguageCode;
              const firstCorpus = CORPORA.find((c) => c.language === lang);
              onChange({
                ...settings,
                language: lang,
                corpusId: firstCorpus?.id ?? settings.corpusId,
              });
            }}
          />
        </section>

        {/* 02 / CORPUS */}
        <section className="drawer-section">
          <div className="drawer-section-head">
            <label htmlFor="corpus-select" className="drawer-section-label tabular">
              <span>02</span>Corpus
            </label>
            <div className="drawer-head-links">
              {onOpenFinder && (
                <button
                  type="button"
                  className="text-link"
                  onClick={() => {
                    onClose();
                    onOpenFinder();
                  }}
                >
                  {isSentenceCorpus ? 'Find passage' : 'Find verse'}
                </button>
              )}
              <button
                type="button"
                className="text-link"
                onClick={() => {
                  onLoadExample();
                  onClose();
                }}
              >
                {exampleLabel}
              </button>
            </div>
          </div>
          <SwissSelect
            id="corpus-select"
            ariaLabel="Corpus"
            value={settings.corpusId}
            options={availableCorpora.map((c) => ({
              value: c.id,
              label: c.name,
              badge:
                c.archaicLevel === 'archaic'
                  ? 'Archaic'
                  : c.archaicLevel === 'dated'
                    ? 'Dated'
                    : undefined,
              badgeStrong: c.archaicLevel === 'archaic',
            }))}
            onChange={(nextCorpusId) => onChange({ ...settings, corpusId: nextCorpusId })}
          />
          {manifest && (
            <p className="corpus-caption tabular">
              <span className="corpus-caption-main">
                <span>{manifest.subtitle}</span>
                {activeCorpus.archaicLevel && (
                  <span
                    className={`archaic-tag tabular${
                      activeCorpus.archaicLevel === 'archaic' ? ' archaic-tag--strong' : ''
                    }`}
                    title={activeCorpus.archaicNote}
                  >
                    {activeCorpus.archaicLevel === 'archaic' ? 'Archaic' : 'Dated'}
                  </span>
                )}
              </span>
              <span>
                {manifest.quizVerses.toLocaleString()}{' '}
                {isSentenceCorpus ? 'sentences' : 'verses'}
              </span>
            </p>
          )}
          {!manifest && activeCorpus.archaicLevel && (
            <p className="corpus-caption tabular">
              <span
                className={`archaic-tag tabular${
                  activeCorpus.archaicLevel === 'archaic' ? ' archaic-tag--strong' : ''
                }`}
                title={activeCorpus.archaicNote}
              >
                {activeCorpus.archaicLevel === 'archaic' ? 'Archaic' : 'Dated'}
              </span>
            </p>
          )}
        </section>

        {/* 03 / FONT AXES (ALLO) */}
        <section className="drawer-section">
          <div className="drawer-section-head">
            <span className="drawer-section-label tabular">
              <span>03</span>Allo Font Axes
            </span>
            <button
              type="button"
              className="text-link"
              onClick={() => updateAxes({ ...DEFAULT_FONT_AXES })}
            >
              Reset
            </button>
          </div>

          <div className="specimen-box">
            <p className="specimen-sample" lang={activeLanguage.code} style={specimenStyle}>
              {activeLanguage.specimen}
            </p>
            <p className="specimen-coords tabular">
              wght {fontAxes.wght} · ROND {fontAxes.rond} · opsz{' '}
              {fontAxes.opszAuto ? 'auto' : fontAxes.opsz} · {formatTracking(fontAxes.tracking)}
            </p>
          </div>

          {/* wght */}
          <div className="axis-control">
            <div className="axis-row">
              <label htmlFor="axis-wght" className="axis-name">
                <span>{ALLO_AXIS_LIMITS.wght.label}</span>
                <span className="axis-tag">{ALLO_AXIS_LIMITS.wght.tag}</span>
              </label>
              <span className="axis-value tabular">{fontAxes.wght}</span>
            </div>
            <input
              id="axis-wght"
              type="range"
              className="swiss-slider"
              min={ALLO_AXIS_LIMITS.wght.min}
              max={ALLO_AXIS_LIMITS.wght.max}
              step={ALLO_AXIS_LIMITS.wght.step}
              value={fontAxes.wght}
              onInput={(e) => updateAxes({ wght: Number((e.target as HTMLInputElement).value) })}
              onChange={(e) => updateAxes({ wght: Number(e.target.value) })}
            />
          </div>

          {/* ROND */}
          <div className="axis-control">
            <div className="axis-row">
              <label htmlFor="axis-rond" className="axis-name">
                <span>{ALLO_AXIS_LIMITS.rond.label}</span>
                <span className="axis-tag">{ALLO_AXIS_LIMITS.rond.tag}</span>
              </label>
              <span className="axis-value tabular">{fontAxes.rond}</span>
            </div>
            <input
              id="axis-rond"
              type="range"
              className="swiss-slider"
              min={ALLO_AXIS_LIMITS.rond.min}
              max={ALLO_AXIS_LIMITS.rond.max}
              step={ALLO_AXIS_LIMITS.rond.step}
              value={fontAxes.rond}
              onInput={(e) => updateAxes({ rond: Number((e.target as HTMLInputElement).value) })}
              onChange={(e) => updateAxes({ rond: Number(e.target.value) })}
            />
            <div className="preset-row" role="group" aria-label="Roundness presets">
              {ROND_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  className="preset-btn tabular"
                  aria-pressed={fontAxes.rond === p.value}
                  onClick={() => updateAxes({ rond: p.value })}
                >
                  {p.label} {p.value}
                </button>
              ))}
            </div>
          </div>

          {/* opsz */}
          <div className="axis-control">
            <div className="axis-row">
              <label htmlFor="axis-opsz" className="axis-name">
                <span>{ALLO_AXIS_LIMITS.opsz.label}</span>
                <span className="axis-tag">{ALLO_AXIS_LIMITS.opsz.tag}</span>
              </label>
              <span className="axis-value tabular">
                {fontAxes.opszAuto ? 'Auto' : fontAxes.opsz}
              </span>
            </div>
            <input
              id="axis-opsz"
              type="range"
              className="swiss-slider"
              min={ALLO_AXIS_LIMITS.opsz.min}
              max={ALLO_AXIS_LIMITS.opsz.max}
              step={ALLO_AXIS_LIMITS.opsz.step}
              value={fontAxes.opsz}
              disabled={fontAxes.opszAuto}
              onInput={(e) =>
                updateAxes({
                  opsz: Number((e.target as HTMLInputElement).value),
                  opszAuto: false,
                })
              }
              onChange={(e) => updateAxes({ opsz: Number(e.target.value), opszAuto: false })}
            />
            <div className="preset-row" role="group" aria-label="Optical size presets">
              <button
                type="button"
                className="preset-btn"
                aria-pressed={fontAxes.opszAuto}
                onClick={() => updateAxes({ opszAuto: !fontAxes.opszAuto })}
              >
                Auto
              </button>
              {OPSZ_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  className="preset-btn tabular"
                  aria-pressed={!fontAxes.opszAuto && fontAxes.opsz === p.value}
                  onClick={() => updateAxes({ opsz: p.value, opszAuto: false })}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          {/* Kerning / letter-spacing */}
          <div className="axis-control">
            <div className="axis-row">
              <label htmlFor="axis-tracking" className="axis-name">
                <span>{ALLO_AXIS_LIMITS.tracking.label}</span>
                <span className="axis-tag">{ALLO_AXIS_LIMITS.tracking.tag}</span>
              </label>
              <span className="axis-value tabular">{formatTracking(fontAxes.tracking)}</span>
            </div>
            <input
              id="axis-tracking"
              type="range"
              className="swiss-slider"
              min={ALLO_AXIS_LIMITS.tracking.min}
              max={ALLO_AXIS_LIMITS.tracking.max}
              step={ALLO_AXIS_LIMITS.tracking.step}
              value={fontAxes.tracking}
              onInput={(e) =>
                updateAxes({ tracking: Number((e.target as HTMLInputElement).value) })
              }
              onChange={(e) => updateAxes({ tracking: Number(e.target.value) })}
            />
            <div className="preset-row" role="group" aria-label="Kerning presets">
              {TRACKING_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  className="preset-btn tabular"
                  aria-pressed={Math.abs(fontAxes.tracking - p.value) < 0.0005}
                  onClick={() => updateAxes({ tracking: p.value })}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>
        </section>

        {/* 04 / APPEARANCE & PRACTICE */}
        <section className="drawer-section">
          <div className="drawer-section-head">
            <span className="drawer-section-label tabular">
              <span>04</span>Interface & Practice
            </span>
          </div>

          <div className="segment-group">
            <span className="segment-title">Appearance</span>
            <div className="segmented" role="group" aria-label="Color theme">
              {(
                [
                  ['system', 'System'],
                  ['light', 'Light'],
                  ['dark', 'Dark'],
                ] as [ThemeMode, string][]
              ).map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  className="segmented-btn"
                  aria-pressed={settings.theme === mode}
                  onClick={() => onChange({ ...settings, theme: mode })}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="segment-group">
            <span className="segment-title">
              Diacritics ({activeLanguage.diacritics.join(' ')})
            </span>
            <div className="segmented" role="group" aria-label="Diacritic tolerance">
              {(['strict', 'lenient'] as DiacriticMode[]).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  className="segmented-btn"
                  aria-pressed={settings.diacriticMode === mode}
                  onClick={() => onChange({ ...settings, diacriticMode: mode })}
                >
                  {mode === 'strict' ? 'Strict' : 'Lenient'}
                </button>
              ))}
            </div>
          </div>

          <div className="segment-group">
            <span className="segment-title">Meanings</span>
            <div className="segmented" role="group" aria-label="Form meanings display">
              {(
                [
                  ['always', 'Always'],
                  ['after-check', 'After check'],
                  ['off', 'Off'],
                ] as [GlossMode, string][]
              ).map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  className="segmented-btn"
                  aria-pressed={settings.glossMode === mode}
                  onClick={() => onChange({ ...settings, glossMode: mode })}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="segment-group">
            <span className="segment-title">Grammar cues (gender / you)</span>
            <div className="segmented" role="group" aria-label="Grammar cues display">
              <button
                type="button"
                className="segmented-btn"
                aria-pressed={settings.showGrammarCues}
                onClick={() => onChange({ ...settings, showGrammarCues: true })}
              >
                Auto
              </button>
              <button
                type="button"
                className="segmented-btn"
                aria-pressed={!settings.showGrammarCues}
                onClick={() => onChange({ ...settings, showGrammarCues: false })}
              >
                Off
              </button>
            </div>
          </div>

          <div className="segment-group">
            <span className="segment-title">Word forms ({activeLanguage.name})</span>
            <div className="form-checks" role="group" aria-label="Word forms to quiz">
              {langCategories.map(({ kind, label, shortTag }) => {
                const checked = activeWordForms[kind];
                const isLastChecked = checked && checkedLangCount <= 1;
                return (
                  <label
                    key={kind}
                    className={`form-check${checked ? ' form-check--checked' : ''}${
                      isLastChecked ? ' form-check--locked' : ''
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={isLastChecked}
                      onChange={() => toggleWordForm(kind)}
                    />
                    <span className="form-check-box" aria-hidden="true">
                      {checked ? '✓' : ''}
                    </span>
                    <span className="form-check-label">{label}</span>
                    <span className="form-check-tag tabular">{shortTag}</span>
                  </label>
                );
              })}
            </div>
          </div>

          <div className="segment-group">
            <span className="segment-title">Default forms</span>
            <div className="segmented" role="group" aria-label="Default base forms">
              <button
                type="button"
                className="segmented-btn"
                aria-pressed={!settings.includeBaseForms}
                onClick={() => onChange({ ...settings, includeBaseForms: false })}
              >
                Inflected only
              </button>
              <button
                type="button"
                className="segmented-btn"
                aria-pressed={settings.includeBaseForms}
                onClick={() => onChange({ ...settings, includeBaseForms: true })}
              >
                Include base
              </button>
            </div>
          </div>

          <DualRangeSlider
            idPrefix="verbs"
            label={verbsOnly ? 'Verbs' : 'Blanks'}
            minLimit={VERB_RANGE_MIN}
            maxLimit={VERB_RANGE_MAX}
            valueMin={settings.verbRange.min}
            valueMax={settings.verbRange.max}
            scaleLabels={['1', '4', '7', '10+']}
            onChange={(min, max) => onChange({ ...settings, verbRange: { min, max } })}
          />

          <DualRangeSlider
            idPrefix="verses"
            label={isSentenceCorpus ? 'Sentences' : 'Verses'}
            minLimit={VERSE_RANGE_MIN}
            maxLimit={VERSE_RANGE_MAX}
            valueMin={settings.verseRange.min}
            valueMax={settings.verseRange.max}
            scaleLabels={['1', '2', '3', '4', '5+']}
            onChange={(min, max) => onChange({ ...settings, verseRange: { min, max } })}
          />
        </section>
      </aside>
    </div>
  );
};
