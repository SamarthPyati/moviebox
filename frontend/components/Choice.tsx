'use client';
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react';

export type Item = { id: string; label: string; count?: number; native?: string; lang?: string };
type Props = { label: string; items: Item[]; value: string; onChange: (id: string) => void; any?: string; prefix?: string; find?: string; compact?: boolean };

const plain = (s: string) => s.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '');

/** A drop-down that shows every choice at once. `any` is the text when nothing is chosen, and makes the choice clearable.
    `prefix` goes before the choice once made, where it would be unclear alone. `find` adds a search box, for long lists. */
export default function Choice({ label, items, value, onChange, any, prefix = '', find, compact }: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const keys = useRef<HTMLElement | null>(null); // what holds the keyboard while open
  const typed = useRef({ text: '', at: 0 });
  const id = useId();
  const chosen = items.find((i) => i.id === value);
  const now = chosen ? prefix + chosen.label : any;
  const words = plain(query.trim());
  const shown = words ? items.filter((i) => plain(`${i.label} ${i.native ?? ''}`).includes(words)) : items;

  function show() {
    setQuery('');
    setActive(Math.max(0, items.findIndex((i) => i.id === value)));
    setOpen(true);
  }
  function close(refocus = true) {
    setOpen(false);
    if (refocus) trigger.current?.focus();
  }
  function pick(item?: Item) {
    if (!item || item.count === 0) return;
    close();
    if (item.id !== value) onChange(item.id);
    else if (any) onChange('');
  }

  useEffect(() => {
    if (!open) return;
    // On a touch screen, focusing the search box would bring up the keyboard over the choices.
    if (!find || window.matchMedia('(hover: hover)').matches) keys.current?.focus({ preventScroll: true });
    const outside = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [open, find]);

  useLayoutEffect(() => { // keep the panel inside the window
    if (!open || !panel.current) return;
    const over = panel.current.getBoundingClientRect().right - (document.documentElement.clientWidth - 20);
    if (over > 0) panel.current.style.marginLeft = `${-over}px`;
  }, [open]);

  useEffect(() => { if (open) document.getElementById(`${id}-${active}`)?.scrollIntoView({ block: 'nearest' }); }, [open, active, id]);

  function onKeyDown(e: KeyboardEvent) {
    const last = shown.length - 1;
    const to = { ArrowDown: Math.min(active + 1, last), ArrowUp: Math.max(active - 1, 0), PageDown: last, PageUp: 0, ...(!find && { Home: 0, End: last }) }[e.key];
    if (e.key === 'Escape') { e.preventDefault(); close(); }
    else if (e.key === 'Enter' || (e.key === ' ' && !find)) { e.preventDefault(); pick(shown[active]); }
    else if (e.key === 'Tab') setOpen(false);
    else if (to !== undefined) { e.preventDefault(); setActive(to); }
    else if (!find && e.key.length === 1 && !e.metaKey && !e.ctrlKey) {
      typed.current = { text: (e.timeStamp - typed.current.at < 700 ? typed.current.text : '') + plain(e.key), at: e.timeStamp };
      const hit = shown.findIndex((i) => plain(i.label).startsWith(typed.current.text));
      if (hit >= 0) setActive(hit);
    }
  }

  const listing = { 'aria-controls': `${id}-list`, 'aria-activedescendant': shown.length ? `${id}-${active}` : undefined };
  return (
    <div ref={box} className="sm:relative">
      <div className={`field flex items-stretch !p-0 font-semibold ${any && chosen ? 'choice-set' : ''}`}>
        <button ref={trigger} type="button" aria-label={`${label}: ${now}`} aria-haspopup="listbox" aria-expanded={open}
          onClick={() => (open ? close() : show())} onKeyDown={(e) => { if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); show(); } }}
          className={`flex items-center gap-3 ${compact ? 'px-3 py-2' : 'px-4 py-3'}`}>
          {now}
          <svg aria-hidden viewBox="0 0 14 9" className={`h-2 w-3.5 transition-[rotate] duration-200 ${open ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="2.5"><path d="m1 1 6 6 6-6" /></svg>
        </button>
        {any && chosen && (
          <button type="button" aria-label={`Clear ${label}`} onClick={() => { onChange(''); close(); }} className="grid w-11 place-content-center transition-transform active:scale-90">
            <svg aria-hidden viewBox="0 0 12 12" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="m1 1 10 10M11 1 1 11" /></svg>
          </button>
        )}
      </div>
      {open && (
        <div ref={panel} onKeyDown={onKeyDown} className={`choice unfold ${find ? 'sm:w-[38rem]' : 'sm:w-max sm:min-w-full'}`}>
          {find && (
            <input ref={(e) => { keys.current = e; }} role="combobox" aria-expanded aria-autocomplete="list" aria-label={find} placeholder={find} {...listing}
              value={query} onChange={(e) => { setQuery(e.target.value); setActive(0); }} className="choice-find" />
          )}
          <ul id={`${id}-list`} ref={find ? undefined : (e) => { keys.current = e; }} role="listbox" aria-label={label} tabIndex={find ? undefined : -1} {...(!find && listing)}
            className={`max-h-[min(26rem,55vh)] overflow-y-auto p-2 outline-none ${find ? 'gap-x-2 sm:columns-2' : ''}`}>
            {shown.map((item, i) => (
              <li key={item.id} id={`${id}-${i}`} role="option" aria-selected={item.id === value} aria-disabled={item.count === 0 || undefined} data-active={i === active || undefined}
                onPointerMove={() => i !== active && setActive(i)} onClick={() => pick(item)} className="choice-item">
                <span>{item.label}</span>
                {item.native && <span lang={item.lang} className="choice-aside">{item.native}</span>}
                {item.count !== undefined && <span className="choice-aside ml-auto tabular-nums">{item.count.toLocaleString('en')}</span>}
              </li>
            ))}
          </ul>
          {!shown.length && <p className="px-5 pb-5">Nothing called "{query.trim()}".</p>}
        </div>
      )}
    </div>
  );
}
