'use client';
import { useEffect, useRef, useState } from 'react';
import Choice from '@/components/Choice';
import LeadFilm from '@/components/LeadFilm';
import Marquee from '@/components/Marquee';
import MovieCard from '@/components/MovieCard';
import RatingsRefresh from '@/components/RatingsRefresh';
import { api, message, type Kind, type Movie, type Options } from '@/lib/api';
import { address, extend, recall, remember } from '@/lib/shown';
import { withTransition } from '@/lib/transition';
import { MOOD_IDS, useMood, voice } from '@/lib/mood';

type Filters = { mood: string; genre: string; industry: string; rating: string; length: string; gems: boolean; mine: boolean; saved: boolean; seed: number | null };
// Shown at once when coming back, so that the page has its full height before the browser restores the scroll position.
let lastOptions: Options | null = null;

const FIRST = 21; // the lead, then rows of five
const MORE = 20;

// Each industry in its own script.
const scripts: Record<string, [native: string, lang: string]> = {
  bollywood: ['हिन्दी', 'hi'], sandalwood: ['ಕನ್ನಡ', 'kn'], kollywood: ['தமிழ்', 'ta'], tollywood: ['తెలుగు', 'te'], mollywood: ['മലയാളം', 'ml'],
  bengali: ['বাংলা', 'bn'], marathi: ['मराठी', 'mr'], punjabi: ['ਪੰਜਾਬੀ', 'pa'], korean: ['한국어', 'ko'], japanese: ['日本語', 'ja'], chinese: ['中文', 'zh'],
  french: ['français', 'fr'], spanish: ['español', 'es'], italian: ['italiano', 'it'], iranian: ['فارسی', 'fa'],
};

const RATINGS = ['6', '7', '7.5', '8', '8.5', '9']; // as offered by the server
const LENGTHS = ['90', '120', '150', '180'];
const roll = () => Math.floor(Math.random() * 2 ** 32);

// Kept in the address so that going back from a film shows the same draw.
function readFilters(kind: Kind): Filters {
  const q = new URLSearchParams(window.location.search);
  const mood = MOOD_IDS.includes(q.get('mood') ?? '') ? q.get('mood')! : 'any';
  const seed = q.get('seed');
  return { mood, genre: q.get('genre') ?? '', industry: q.get('industry') ?? '', rating: RATINGS.includes(q.get('rating') ?? '') ? q.get('rating')! : '', length: kind === 'film' && LENGTHS.includes(q.get('runtime') ?? '') ? q.get('runtime')! : '', gems: q.has('gems'), mine: q.has('mine'), saved: q.has('saved'), seed: seed && /^\d{1,10}$/.test(seed) && +seed < 2 ** 32 ? +seed : mood === 'any' ? roll() : null };
}

/** What to ask the server for, apart from the kind. */
function toQuery(f: Filters) {
  const q: Record<string, string> = {};
  if (f.mood !== 'any') q.mood = f.mood;
  if (f.genre) q.genre = f.genre;
  if (f.industry) q.industry = f.industry;
  if (f.rating) q.rating = f.rating;
  if (f.gems) q.discovery = 'hidden-gems';
  if (f.length) q.runtime = f.length;
  if (f.mine) q.mine = 'true';
  if (f.saved) q.saved = 'true';
  if (f.seed !== null) q.seed = String(f.seed);
  return q;
}

const copy = {
  film: { path: '/', loading: 'Finding films...', end: 'That is every film that fits.', unsaved: 'No film on your watchlist fits. Save some, or clear a filter.', empty: 'No films left that fit. Try another mood, or clear a filter.' },
  series: { path: '/series/', loading: 'Finding series...', end: 'That is every series that fits.', unsaved: 'No series on your watchlist fits. Save some, or clear a filter.', empty: 'No series left that fit. Try another mood, or clear a filter.' },
};

export default function Discover({ kind }: { kind: Kind }) {
  const [before] = useState(recall); // set when coming back from a film
  const [options, setOptions] = useState(before && lastOptions);
  const [tastes, setTastes] = useState<string[]>([]);
  const [services, setServices] = useState<string[]>([]);
  const [choosing, setChoosing] = useState(false); // the list of services is open
  const [filters, setFilters] = useState<Filters | null>(() => before && readFilters(kind));
  const [refresh, setRefresh] = useState(0);
  const [reacted, setReacted] = useState(false);
  const [movies, setMovies] = useState<Movie[] | null>(before?.movies ?? null);
  const [loading, setLoading] = useState(!before);
  const [done, setDone] = useState(before?.done ?? false); // nothing more to show
  const [adding, setAdding] = useState<AbortController | null>(null);
  const [error, setError] = useState('');
  const [parade, setParade] = useState<number | null>(null); // the draw being shown as a marquee
  const surprised = useRef(false);
  const listed = useRef(before ? `${before.address}#0` : ''); // the request whose results are on the page
  const mood = filters?.mood ?? 'any';
  useMood(mood);

  const set = (change: Partial<Filters>) => setFilters((f) => f && { ...f, ...change });

  useEffect(() => {
    setFilters(readFilters(kind));
    api.preferences().then((p) => {
      setTastes(p.tastes);
      setServices(p.services);
      if (!p.services.length) setFilters((f) => (f?.mine ? { ...f, mine: false } : f)); // an old address
    }).catch((e) => setError(message(e)));
  }, [kind]);

  const { genre = '', industry = '', rating = '', length = '', gems = false, mine = false, saved = false } = filters ?? {};
  useEffect(() => { // again on each change, for the number of titles beside every choice
    const abort = new AbortController();
    api.options({ kind, ...(genre && { genre }), ...(industry && { industry }), ...(rating && { rating }), ...(gems && { gems: 'true' }), ...(mine && { mine: 'true' }), ...(length && { runtime: length }), ...(saved && { saved: 'true' }) }, abort.signal)
      .then((o) => { lastOptions = o; setOptions(o); }).catch((e) => { if (!abort.signal.aborted) setError(message(e)); });
    return () => abort.abort();
  }, [kind, genre, industry, rating, length, gems, mine, saved, mine && refresh]);

  useEffect(() => {
    if (!filters) return;
    const { discovery, ...url } = toQuery(filters);
    if (discovery) url.gems = '1';
    window.history.replaceState(null, '', `${copy[kind].path}?${new URLSearchParams(url)}`);

    const request = `${address()}#${refresh}`;
    if (listed.current === request) return setLoading(false);
    const abort = new AbortController();
    const surprise = surprised.current;
    surprised.current = false;
    setLoading(true);
    api.recommendations({ ...toQuery(filters), kind, limit: String(FIRST) }, abort.signal)
      .then((d) => withTransition(() => {
        listed.current = request;
        remember(d.results, d.results.length < FIRST);
        setDone(d.results.length < FIRST); setMovies(d.results); setParade(surprise ? filters.seed : null); setReacted(false); setError(''); setLoading(false);
      }))
      .catch((e) => { if (!abort.signal.aborted) { setError(message(e)); setLoading(false); } });
    return () => abort.abort();
  }, [filters, refresh, kind]);

  useEffect(() => () => { adding?.abort(); }, [adding, filters, refresh]);

  /** Continues the same list, taking into account anything reacted to since. */
  async function more() {
    if (!filters || !movies) return;
    const abort = new AbortController();
    setAdding(abort);
    try {
      const { results } = await api.recommendations({ ...toQuery(filters), kind, limit: String(MORE), shown: movies.map((m) => m.id).join() }, abort.signal);
      extend(results, results.length < MORE);
      setMovies([...movies, ...results]);
      setDone(results.length < MORE);
      setError('');
    } catch (e) {
      if (!abort.signal.aborted) setError(message(e));
    } finally {
      setAdding(null);
    }
  }

  async function toggleTaste(t: string) {
    const before = tastes;
    const next = tastes.includes(t) ? tastes.filter((x) => x !== t) : [...tastes, t];
    setTastes(next);
    try {
      await api.updatePreferences({ tastes: next });
      setRefresh((n) => n + 1);
    } catch (e) {
      setTastes(before);
      setError(message(e));
    }
  }

  async function toggleService(name: string) {
    const before = services;
    const next = services.includes(name) ? services.filter((x) => x !== name) : [...services, name];
    setServices(next);
    try {
      await api.updatePreferences({ services: next });
      if (mine && next.length) setRefresh((n) => n + 1);
      else if (mine) set({ mine: false });
    } catch (e) {
      setServices(before);
      setError(message(e));
    }
  }

  const lead = movies?.find((m) => m.backdrop_path);
  const rest = movies?.filter((m) => m !== lead) ?? [];
  return (
    <>
      <section className="pb-12 pt-8 md:pt-12">
        <h1 className="text-lg font-semibold">{kind === 'series' ? 'What kind of series are you in the mood for?' : 'What are you in the mood for?'}</h1>
        <div className="mt-4 flex flex-wrap items-baseline gap-x-6 gap-y-1 md:gap-x-9">
          {[{ id: 'any', label: 'Anything' }, ...(options?.moods ?? [])].map((m) => (
            <button key={m.id} style={voice(m.id)} aria-pressed={mood === m.id} onClick={() => set({ mood: m.id, seed: m.id === 'any' ? roll() : null })}
              className="voice mood text-[clamp(1.75rem,3.7vw,3.4rem)]">
              {m.label}
            </button>
          ))}
        </div>
        <div className="relative z-10 mt-9 flex flex-wrap items-center gap-3">
          <button onClick={() => { surprised.current = !window.matchMedia('(prefers-reduced-motion: reduce)').matches; set({ seed: roll() }); }} className="btn btn-on">Surprise me</button>
          <Choice label="Genre" any="Any genre" find="Find a genre" value={genre} onChange={(g) => set({ genre: g })} items={options?.genres ?? []} />
          <Choice label="Industry" any="Any industry" find="Find an industry or language" value={industry} onChange={(i) => set({ industry: i })}
            items={(options?.industries ?? []).map((i) => ({ ...i, native: scripts[i.id]?.[0], lang: scripts[i.id]?.[1] }))} />
          <Choice label="IMDb rating" any="Any IMDb rating" prefix="IMDb " value={rating} onChange={(r) => set({ rating: r })} items={options?.ratings ?? []} />
          {kind === 'film' && <Choice label="Length" any="Any length" value={length} onChange={(l) => set({ length: l })} items={options?.lengths ?? []} />}
          <label className="flex cursor-pointer items-center gap-3 px-2 py-3 font-semibold">
            <input type="checkbox" checked={filters?.gems ?? false} onChange={(e) => set({ gems: e.target.checked })} className="check" />Hidden gems only
          </label>
          <label className="flex cursor-pointer items-center gap-3 px-2 py-3 font-semibold">
            <input type="checkbox" checked={mine} onChange={(e) => (services.length ? set({ mine: e.target.checked }) : setChoosing(true))} className="check" />On my services
          </label>
          <label className="flex cursor-pointer items-center gap-3 px-2 py-3 font-semibold">
            <input type="checkbox" checked={saved} onChange={(e) => set({ saved: e.target.checked })} className="check" />From my watchlist
          </label>
          {reacted && <button onClick={() => setRefresh((n) => n + 1)} className="btn">Update picks</button>}
        </div>
        <details className="mt-5">
          <summary className="inline-block cursor-pointer py-1 font-semibold underline underline-offset-4">What you usually like{tastes.length > 0 && ` (${tastes.length})`}</summary>
          <div className="mt-4 grid max-w-4xl gap-x-8 sm:grid-cols-2">
            {options?.tastes.map((t) => (
              <label key={t} className="flex cursor-pointer items-center gap-3 py-2">
                <input type="checkbox" checked={tastes.includes(t)} onChange={() => toggleTaste(t)} className="check" />{t}
              </label>
            ))}
          </div>
        </details>
        <details className="mt-3" open={choosing} onToggle={(e) => setChoosing(e.currentTarget.open)}>
          <summary className="inline-block cursor-pointer py-1 font-semibold underline underline-offset-4">Your streaming services{services.length > 0 && ` (${services.length})`}</summary>
          {!services.length && <p className="mt-3 text-soft">Choose the ones you have, then tick &ldquo;On my services&rdquo;.</p>}
          {options && !options.services.length && <p className="mt-3 text-soft">Nothing is listed for your country yet.</p>}
          <div className="mt-4 grid max-w-5xl gap-x-8 sm:grid-cols-2 lg:grid-cols-3">
            {options?.services.map((s) => (
              <label key={s.id} className="flex cursor-pointer items-center gap-3 py-2">
                <input type="checkbox" checked={services.includes(s.id)} onChange={() => toggleService(s.id)} className="check" />{s.label}
                <span className="text-sm tabular-nums text-soft">{s.count.toLocaleString('en')}</span>
              </label>
            ))}
          </div>
        </details>
        <RatingsRefresh onChanged={() => setRefresh((n) => n + 1)} />
      </section>

      {error && <p role="alert" className="mb-8 bg-ink p-5 font-semibold text-ground">{error}</p>}
      {!movies && loading && <p>{copy[kind].loading}</p>}
      <div aria-busy={loading} className={`transition-opacity ${loading && movies ? 'opacity-50' : ''}`}>
        {lead && (
          <div className="relative">
            <div className={`arrive ${parade !== null ? 'invisible opacity-0' : ''}`}><LeadFilm key={lead.id} movie={lead} onChange={() => setReacted(true)} /></div>
            {parade !== null && <Marquee key={parade} chosen={lead} others={rest} onDone={() => setParade(null)} />}
          </div>
        )}
        <div className="wall mt-14">{rest.map((m, i) => <MovieCard key={m.id} movie={m} still={i >= FIRST} onChange={() => setReacted(true)} />)}</div>
      </div>
      {!!movies?.length && (
        <div className="mt-16 flex justify-center">
          {done ? <p className="text-soft">{copy[kind].end}</p>
            : <button onClick={more} disabled={!!adding || loading} className="btn px-10 py-4 text-lg">{adding ? 'Finding more...' : 'Show more'}</button>}
        </div>
      )}
      <p role="status" className="sr-only">{movies && movies.length > FIRST && `Showing ${movies.length} titles`}</p>
      {!loading && !error && movies?.length === 0 && <p className="text-lg">{saved ? copy[kind].unsaved : copy[kind].empty}</p>}
    </>
  );
}
