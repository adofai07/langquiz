import React, { useEffect, useId, useRef, useState } from 'react';
import { foldSearchText } from '../services/dictionaryLoader';

export interface SwissSelectOption {
  value: string;
  label: string;
  badge?: string;
  badgeStrong?: boolean;
}

interface SwissSelectProps {
  id?: string;
  ariaLabel?: string;
  ariaLabelledBy?: string;
  value: string;
  options: SwissSelectOption[];
  onChange: (value: string) => void;
  className?: string;
}

export const SwissSelect: React.FC<SwissSelectProps> = ({
  id,
  ariaLabel,
  ariaLabelledBy,
  value,
  options,
  onChange,
  className = '',
}) => {
  const [open, setOpen] = useState(false);
  const [openUpward, setOpenUpward] = useState(false);
  const [activeIdx, setActiveIdx] = useState(() =>
    Math.max(0, options.findIndex((o) => o.value === value))
  );

  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const optionRefs = useRef<Array<HTMLLIElement | null>>([]);
  const typeBufferRef = useRef<{ text: string; timer: number | null }>({
    text: '',
    timer: null,
  });

  const listboxId = useId();
  const selectedIndex = Math.max(0, options.findIndex((o) => o.value === value));
  const selectedOption = options[selectedIndex] ?? options[0];

  // Keep active index synced when value changes externally
  useEffect(() => {
    if (!open) {
      setActiveIdx(selectedIndex);
    }
  }, [selectedIndex, open]);

  // Close on outside click
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent | PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('pointerdown', onPointerDown, true);
    return () => window.removeEventListener('pointerdown', onPointerDown, true);
  }, [open]);

  // Capture-phase Escape so closing the dropdown does not close parent Settings / Finder drawers
  useEffect(() => {
    if (!open) return;
    const onCaptureKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopImmediatePropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onCaptureKey, true);
    return () => window.removeEventListener('keydown', onCaptureKey, true);
  }, [open]);

  // Scroll highlighted option into view while open
  useEffect(() => {
    if (!open) return;
    const el = optionRefs.current[activeIdx];
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ block: 'nearest' });
    }
  }, [open, activeIdx]);

  // Cleanup typeahead timeout on unmount
  useEffect(() => {
    return () => {
      if (typeBufferRef.current.timer !== null) {
        window.clearTimeout(typeBufferRef.current.timer);
      }
    };
  }, []);

  const openMenu = () => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (rect && typeof window !== 'undefined' && window.innerHeight > 0) {
      const spaceBelow = window.innerHeight - rect.bottom;
      const spaceAbove = rect.top;
      setOpenUpward(spaceBelow < 240 && spaceAbove > spaceBelow);
    } else {
      setOpenUpward(false);
    }
    setActiveIdx(selectedIndex);
    setOpen(true);
  };

  const commitSelection = (opt: SwissSelectOption | undefined) => {
    if (!opt) return;
    if (opt.value !== value) {
      onChange(opt.value);
    }
    setOpen(false);
    triggerRef.current?.focus();
  };

  const handleTypeAhead = (key: string) => {
    const buf = typeBufferRef.current;
    if (buf.timer !== null) window.clearTimeout(buf.timer);
    buf.text = (buf.text + key).toLowerCase();
    buf.timer = window.setTimeout(() => {
      buf.text = '';
      buf.timer = null;
    }, 550);

    const folded = foldSearchText(buf.text);
    if (!folded) return;
    const start = open ? activeIdx : selectedIndex;
    for (let offset = 1; offset <= options.length; offset += 1) {
      const idx = (start + offset) % options.length;
      const candidate = foldSearchText(options[idx].label);
      if (candidate.startsWith(folded) || candidate.includes(` ${folded}`)) {
        setActiveIdx(idx);
        if (!open) {
          onChange(options[idx].value);
        }
        return;
      }
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;

    if (!open) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        openMenu();
        return;
      }
      if (e.key.length === 1 && e.key.trim()) {
        e.preventDefault();
        handleTypeAhead(e.key);
      }
      return;
    }

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIdx((i) => (i + 1) % Math.max(1, options.length));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIdx((i) => (i - 1 + options.length) % Math.max(1, options.length));
    } else if (e.key === 'Home') {
      e.preventDefault();
      setActiveIdx(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      setActiveIdx(Math.max(0, options.length - 1));
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      commitSelection(options[activeIdx]);
    } else if (e.key === 'Tab') {
      setOpen(false);
    } else if (e.key.length === 1 && e.key.trim()) {
      e.preventDefault();
      handleTypeAhead(e.key);
    }
  };

  return (
    <div
      ref={rootRef}
      className={`swiss-select-wrap${open ? ' swiss-select-wrap--open' : ''}`}
    >
      <button
        ref={triggerRef}
        id={id}
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listboxId}
        aria-label={ariaLabel}
        aria-labelledby={ariaLabelledBy}
        aria-activedescendant={open && options[activeIdx] ? `${listboxId}-opt-${activeIdx}` : undefined}
        className={`swiss-select swiss-select-trigger${className ? ` ${className}` : ''}`}
        onClick={() => (open ? setOpen(false) : openMenu())}
        onKeyDown={handleKeyDown}
      >
        <span className="swiss-select-value">
          <span className="swiss-select-label">{selectedOption?.label ?? ''}</span>
          {selectedOption?.badge && (
            <span
              className={`archaic-tag tabular${
                selectedOption.badgeStrong ? ' archaic-tag--strong' : ''
              }`}
            >
              {selectedOption.badge}
            </span>
          )}
        </span>
        <svg
          className="swiss-select-chevron"
          width="12"
          height="12"
          viewBox="0 0 12 12"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M2.25 4.25L6 8L9.75 4.25"
            stroke="currentColor"
            strokeWidth="1.4"
            strokeLinecap="square"
          />
        </svg>
      </button>

      {open && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={ariaLabel}
          className={`swiss-select-menu${openUpward ? ' swiss-select-menu--up' : ''}`}
        >
          {options.map((opt, idx) => {
            const isSelected = opt.value === value;
            const isActive = idx === activeIdx;
            return (
              <li
                key={opt.value}
                id={`${listboxId}-opt-${idx}`}
                ref={(el) => {
                  optionRefs.current[idx] = el;
                }}
                role="option"
                aria-selected={isSelected}
                className={`swiss-select-option${
                  isSelected ? ' swiss-select-option--selected' : ''
                }${isActive ? ' swiss-select-option--active' : ''}`}
                onMouseEnter={() => setActiveIdx(idx)}
                onMouseDown={(e) => {
                  // Prevent trigger blur before selection registers
                  e.preventDefault();
                }}
                onClick={() => commitSelection(opt)}
              >
                <span className="swiss-select-option-label">{opt.label}</span>
                {opt.badge && (
                  <span
                    className={`archaic-tag tabular${
                      opt.badgeStrong ? ' archaic-tag--strong' : ''
                    }`}
                  >
                    {opt.badge}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
};
