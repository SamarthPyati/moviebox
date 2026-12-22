'use client';
import { useEffect, useState } from 'react';
import Choice from '@/components/Choice';
import MovieCard from '@/components/MovieCard';
import { api, message, type Kind, type LibraryState, type Movie } from '@/lib/api';

const tabs = [
  { id: 'watchlist', label: 'Watchlist', empty: 'Films and series you save will appear here.' },
  { id: 'watched', label: 'Watched', empty: 'Mark what you have watched and rate it to improve your recommendations.' },
  { id: 'skipped', label: 'Skipped', empty: 'What you skip will appear here, in case you change your mind.' },
] as const;

const kinds = [{ id: '', label: 'Films and series' }, { id: 'film', label: 'Films only' }, { id: 'series', label: 'Series only' }];

export default function Library() {
  const [tab, setTab] = useState<(typeof tabs)[number]>(tabs[0]);
  const [movies, setMovies] = useState<Movie[] | null>(null);
  const [kind, setKind] = useState<Kind | ''>('');
  const [error, setError] = useState('');

  useEffect(() => { api.library().then((d) => setMovies(d.results)).catch((e) => setError(message(e))); }, []);

  const change = (id: number, library: LibraryState) => setMovies((all) => all && all.map((m) => (m.id === id ? { ...m, library } : m)));
  const mine = movies?.filter((m) => !kind || m.kind === kind);
  const shown = mine?.filter((m) => m.library[tab.id]) ?? [];
  return (
    <section className="pt-8 md:pt-12">
      <h1 className="voice text-5xl md:text-6xl">Library</h1>
      <div className="relative mt-8 flex flex-wrap gap-3">
        {tabs.map((t) => (
          <button key={t.id} aria-pressed={tab.id === t.id} onClick={() => setTab(t)} className={`btn ${tab.id === t.id ? 'btn-on' : ''}`}>
            {t.label}{mine && ` (${mine.filter((m) => m.library[t.id]).length})`}
          </button>
        ))}
        <Choice label="Show" value={kind} onChange={(k) => setKind(k as Kind | '')} items={kinds} />
      </div>
      {error && <p role="alert" className="mt-8 font-semibold">{error}</p>}
      {!movies && !error && <p className="mt-8">Loading...</p>}
      {movies && !shown.length && <p className="mt-8 text-lg">{tab.empty}</p>}
      <div className="wall mt-10">{shown.map((m) => <MovieCard key={m.id} movie={m} onChange={(s) => change(m.id, s)} />)}</div>
    </section>
  );
}
