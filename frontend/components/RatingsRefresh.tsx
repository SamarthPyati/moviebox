'use client';
import { useEffect, useRef, useState } from 'react';
import { api, message, type Ratings } from '@/lib/api';

function when(iso: string) {
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(iso).setHours(0, 0, 0, 0)) / 86_400_000);
  const time = new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return `${days <= 0 ? 'today' : days === 1 ? 'yesterday' : `${days} days ago`} at ${time}`;
}

/** Refresh button and daily switch for IMDb ratings. onChanged runs only if a refresh changed any rating. */
export default function RatingsRefresh({ onChanged }: { onChanged: () => void }) {
  const [status, setStatus] = useState<Ratings | null>(null);
  const [asked, setAsked] = useState(false);
  const [error, setError] = useState('');
  const changed = useRef(onChanged);
  changed.current = onChanged;
  const running = status?.running ?? false;

  const run = (task: Promise<Ratings>) => { setError(''); return task.then(setStatus).catch((e) => setError(message(e))); };
  useEffect(() => { run(api.ratings()); }, []);

  // Ask for progress only while a refresh is running.
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      api.ratings().then((s) => {
        setStatus(s);
        if (!s.running && s.changed) changed.current();
      }).catch((e) => { setError(message(e)); setStatus((s) => s && { ...s, running: false }); });
    }, 700);
    return () => clearInterval(timer);
  }, [running]);

  if (!status) return error ? <p role="alert" className="mt-5 text-sm font-semibold">{error}</p> : <div className="mt-5 h-9" />;
  const problem = error || status.error;
  const result = asked && status.changed !== null ? (status.changed ? `${status.changed.toLocaleString()} ratings changed.` : 'Already up to date.') : '';
  return (
    <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm">
      <button disabled={running} onClick={() => { setAsked(true); run(api.refreshRatings()); }} className="act">{running ? 'Refreshing IMDb ratings...' : 'Refresh IMDb ratings'}</button>
      <label className="flex cursor-pointer items-center gap-2 py-2">
        <input type="checkbox" checked={status.auto} onChange={(e) => run(api.autoRatings(e.target.checked))} className="check scale-90" />Refresh daily
      </label>
      <p role="status" className="text-soft">{!running && (problem || `${result} ${status.checked_at ? `Last checked ${when(status.checked_at)}.` : 'Not loaded yet.'}`)}</p>
    </div>
  );
}
