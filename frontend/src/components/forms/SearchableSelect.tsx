import { Check, ChevronDown, Search } from 'lucide-react';
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type React from 'react';
import { createPortal } from 'react-dom';
import { cn } from '@/shared/utils/cn';
import { listDomId, optionDomId, splitMatch } from './pickerParts';

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
  /** Options with the same group are listed under its heading (an <optgroup>). */
  group?: string;
}

export interface SearchableSelectProps {
  value: string;
  onChange: (value: string) => void;
  options: readonly SelectOption[];
  /** Pairs with a <label htmlFor>. */
  id?: string;
  'aria-label'?: string;
  'aria-labelledby'?: string;
  'aria-describedby'?: string;
  'aria-invalid'?: boolean;
  /** Shown when the value is none of the options. */
  placeholder?: string;
  disabled?: boolean;
  title?: string;
  /** Classes of the field (the closed control), as a native select's were. */
  className?: string;
  onBlur?: () => void;
}

const MENU_MAX_HEIGHT = 300;

interface MenuPosition {
  left: number;
  width: number;
  top?: number;
  bottom?: number;
}

/**
 * The select of every form and filter: a field that opens a menu whose search box has focus and filters the
 * options as you type (the match highlighted, a check on the chosen one). Keyboard: ↓/↑/Enter/Space open
 * (or start typing), ↑/↓/Home/End move, Enter picks, Escape and Tab close and return to the field (Escape
 * does not close a dialog around it). The menu floats above the page, so a dialog or a scrolling table does
 * not clip it. Options come from the caller; a list from the server is EntityPicker.
 */
export function SearchableSelect({
  value,
  onChange,
  options,
  id,
  'aria-label': ariaLabel,
  'aria-labelledby': ariaLabelledBy,
  'aria-describedby': ariaDescribedBy,
  'aria-invalid': ariaInvalid,
  placeholder = 'Select…',
  disabled,
  title,
  className,
  onBlur,
}: SearchableSelectProps): React.ReactElement {
  const baseId = useId();
  const listId = listDomId(baseId);
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [active, setActive] = useState(0);
  const [position, setPosition] = useState<MenuPosition | null>(null);
  // The field's name (its aria-label, <label> or aria-labelledby text), read when the menu opens, names the menu.
  const [fieldName, setFieldName] = useState('options');
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const selected = options.find((o) => o.value === value);
  const query = search.trim();
  const shown = useMemo(() => (query ? options.filter((o) => o.label.toLowerCase().includes(query.toLowerCase())) : [...options]), [options, query]);
  const current = shown.length ? Math.min(Math.max(active, 0), shown.length - 1) : -1;

  const place = () => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const width = Math.max(rect.width, 224);
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8));
    const below = window.innerHeight - rect.bottom;
    // Up when there is no room below and more above.
    setPosition(below < MENU_MAX_HEIGHT && rect.top > below ? { left, width, bottom: window.innerHeight - rect.top + 4 } : { left, width, top: rect.bottom + 4 });
  };

  const nameOfField = (): string => {
    const field = triggerRef.current;
    const labelled = ariaLabelledBy
      ?.split(/\s+/)
      .map((ref) => document.getElementById(ref)?.textContent ?? '')
      .join(' ');
    return (ariaLabel ?? field?.labels?.[0]?.textContent ?? labelled ?? '').trim() || 'options';
  };

  const openMenu = (initialSearch = '') => {
    if (disabled) return;
    setFieldName(nameOfField());
    setSearch(initialSearch);
    setActive(initialSearch ? 0 : Math.max(0, options.findIndex((o) => o.value === value)));
    place();
    setOpen(true);
  };
  const close = (refocus: boolean) => {
    setOpen(false);
    setSearch('');
    if (refocus) triggerRef.current?.focus();
  };
  const pick = (option: SelectOption | undefined) => {
    if (!option || option.disabled) return;
    if (option.value !== value) onChange(option.value);
    close(true);
  };

  // The search box has focus while the menu is open.
  useLayoutEffect(() => {
    if (open) searchRef.current?.focus();
  }, [open]);
  // The active option stays in view.
  useEffect(() => {
    if (open && current >= 0) listRef.current?.querySelector(`[data-index="${current}"]`)?.scrollIntoView?.({ block: 'nearest' });
  }, [open, current]);
  // Follow the field when the page scrolls or resizes; a press outside the field and the menu closes it.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the menu opens or closes only.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (!triggerRef.current?.contains(target) && !menuRef.current?.contains(target)) close(false);
    };
    const onMove = () => place();
    document.addEventListener('mousedown', onDown);
    window.addEventListener('scroll', onMove, true);
    window.addEventListener('resize', onMove);
    return () => {
      document.removeEventListener('mousedown', onDown);
      window.removeEventListener('scroll', onMove, true);
      window.removeEventListener('resize', onMove);
    };
  }, [open]);

  const onTriggerKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      openMenu();
    } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      // Typing on the closed field starts the search.
      e.preventDefault();
      openMenu(e.key);
    }
  };
  const onSearchKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive(Math.min(shown.length - 1, current + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive(Math.max(0, current - 1));
    } else if (e.key === 'Home' && shown.length) {
      e.preventDefault();
      setActive(0);
    } else if (e.key === 'End' && shown.length) {
      e.preventDefault();
      setActive(shown.length - 1);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      pick(shown[current]);
    } else if (e.key === 'Escape' || e.key === 'Tab') {
      // Back to the field: Escape must not also close a dialog around it, and Tab must not leave the
      // menu (it floats outside the dialog) for the end of the page.
      e.preventDefault();
      e.stopPropagation();
      close(true);
    }
  };

  // A run of options with the same group is a group named by its heading (as an <optgroup> was); the options keep their order.
  const sections: { group?: string; start: number; rows: React.ReactNode[] }[] = [];
  shown.forEach((option, index) => {
    if (!sections.length || sections[sections.length - 1].group !== option.group) sections.push({ group: option.group, start: index, rows: [] });
    const rows = sections[sections.length - 1].rows;
    const parts = splitMatch(option.label, query);
    const isSelected = option.value === value;
    rows.push(
      // Keys are handled on the search box, which points at the active option (aria-activedescendant).
      // biome-ignore lint/a11y/useKeyWithClickEvents: see above.
      <div
        key={`${option.value}-${index}`}
        id={optionDomId(baseId, index)}
        data-index={index}
        data-value={option.value}
        role="option"
        tabIndex={-1}
        aria-selected={isSelected}
        aria-disabled={option.disabled || undefined}
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => pick(option)}
        onMouseEnter={() => setActive(index)}
        className={cn(
          'flex items-center gap-2 min-h-8 px-2 rounded-md text-xs',
          option.disabled ? 'cursor-not-allowed text-slate-500' : 'cursor-pointer text-slate-200',
          index === current && 'bg-slate-800'
        )}
      >
        <span className="flex-1 min-w-0 truncate">
          {parts ? (
            <>
              {parts[0]}
              <mark className="bg-cyan-500/25 text-cyan-100 rounded-xs">{parts[1]}</mark>
              {parts[2]}
            </>
          ) : (
            option.label || ' '
          )}
        </span>
        {isSelected && <Check aria-hidden="true" className="w-3.5 h-3.5 shrink-0 text-cyan-400" />}
      </div>
    );
  });

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        id={id}
        role="combobox"
        data-value={value}
        aria-label={ariaLabel}
        aria-labelledby={ariaLabelledBy}
        aria-describedby={ariaDescribedBy}
        aria-invalid={ariaInvalid || undefined}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        disabled={disabled}
        title={title}
        onClick={() => (open ? close(false) : openMenu())}
        onKeyDown={onTriggerKey}
        onBlur={() => !open && onBlur?.()}
        className={cn(
          'inline-flex items-center justify-between gap-2 text-left min-w-0 bg-slate-950 border border-slate-800 rounded-lg px-2 py-1.5 text-xs text-slate-200 focus:outline-hidden focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed',
          className
        )}
      >
        <span className={cn('flex-1 min-w-0 truncate', !selected && 'text-slate-500')}>{selected ? selected.label || ' ' : placeholder}</span>
        <ChevronDown aria-hidden="true" className={cn('w-3.5 h-3.5 shrink-0 text-slate-400 transition-transform', open && 'rotate-180')} />
      </button>

      {open &&
        createPortal(
          <div
            ref={menuRef}
            style={{ position: 'fixed', left: position?.left ?? 0, width: position?.width, top: position?.top, bottom: position?.bottom }}
            className="z-[70] overflow-hidden rounded-xl border border-slate-800 bg-slate-900 shadow-2xl shadow-black/60"
          >
            <div className="relative p-2 border-b border-slate-800">
              <Search aria-hidden="true" className="absolute left-4 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-400" />
              <input
                ref={searchRef}
                type="search"
                aria-label={`Search ${fieldName.toLowerCase()}`}
                aria-controls={listId}
                aria-activedescendant={current >= 0 ? optionDomId(baseId, current) : undefined}
                autoComplete="off"
                placeholder="Search…"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setActive(0);
                }}
                onKeyDown={onSearchKey}
                className="w-full h-8 bg-slate-950 border border-indigo-500/60 rounded-lg pl-8 pr-3 text-xs text-slate-200 placeholder:text-slate-500 focus:outline-hidden"
              />
            </div>
            <div
              ref={listRef}
              id={listId}
              role="listbox"
              aria-label={`${fieldName} options`}
              style={{ maxHeight: MENU_MAX_HEIGHT - 52 }}
              className="overflow-y-auto p-1.5"
            >
              {sections.map((section) =>
                section.group ? (
                  <div key={`group-${section.start}`} role="group" aria-labelledby={`${baseId}-group-${section.start}`}>
                    <div id={`${baseId}-group-${section.start}`} role="presentation" className="px-2 pt-2 pb-1 text-[10px] font-mono uppercase tracking-wide text-slate-500">
                      {section.group}
                    </div>
                    {section.rows}
                  </div>
                ) : (
                  section.rows
                )
              )}
              {shown.length === 0 && <p className="px-2 py-3 text-center text-xs text-slate-400">{query ? `Nothing matches “${query}”` : 'Nothing to choose from'}</p>}
            </div>
          </div>,
          document.body
        )}
    </>
  );
}
