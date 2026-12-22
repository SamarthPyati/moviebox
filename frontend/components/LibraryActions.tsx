'use client';
import { useState } from 'react';
import { api, message, type LibraryState } from '@/lib/api';

type Props = { id: number; title: string; value: LibraryState; onChange: (s: LibraryState) => void; large?: boolean };

const Tick = () => (
  <svg aria-hidden viewBox="0 0 14 12" className="tick h-3 w-3.5" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="M1 6.5 5 10.5 13 1.5" /></svg>
);

export default function LibraryActions({ id, title, value, onChange, large }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [hover, setHover] = useState(0);
  const look = (on: boolean) => (large ? `btn ${on ? 'btn-on' : ''}` : `act ${on ? 'act-on' : ''}`);

  async function update(change: Partial<LibraryState>) {
    setBusy(true);
    setError('');
    try {
      onChange(await api.updateLibrary(id, change));
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className={`flex flex-wrap ${large ? 'gap-3' : 'gap-x-4'}`}>
        {!value.watched && (
          <>
            <button disabled={busy} aria-pressed={value.watchlist} onClick={() => update({ watchlist: !value.watchlist })} className={look(value.watchlist)}>
              {value.watchlist && <Tick />}{value.watchlist ? 'Saved' : 'Save'}
            </button>
            <button disabled={busy} aria-pressed={value.skipped} onClick={() => update({ skipped: !value.skipped })} className={look(value.skipped)}>
              {value.skipped ? 'Skipped' : 'Skip'}
            </button>
          </>
        )}
        <button disabled={busy} aria-pressed={value.watched} onClick={() => update({ watched: !value.watched })} className={look(value.watched)}>{value.watched && <Tick />}Watched</button>
      </div>
      {value.watched && (
        <div role="group" aria-label={`Rate ${title}`} onPointerLeave={() => setHover(0)} className="unfold -ml-1 mt-1 flex">
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} disabled={busy} aria-label={`${n} out of 5`} aria-pressed={value.rating === n} onClick={() => update({ rating: value.rating === n ? null : n })}
              onPointerEnter={(e) => e.pointerType === 'mouse' && setHover(n)}
              className={`star px-1 leading-none ${n <= (hover || (value.rating ?? 0)) ? 'text-accent' : 'text-faint'} ${large ? 'text-4xl' : 'text-2xl'}`}>
              {n <= (hover || (value.rating ?? 0)) ? '★' : '☆'}
            </button>
          ))}
        </div>
      )}
      {error && <p role="alert" className="mt-2 text-sm font-semibold">{error}</p>}
    </div>
  );
}
