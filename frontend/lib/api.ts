import { noteReaction } from './shown';

// Empty in the built app, where the backend serves the pages too.
const API = `${process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'}/api`;

export type LibraryState = { watchlist: boolean; watched: boolean; skipped: boolean; rating: number | null };
export type Kind = 'film' | 'series';
export type Movie = {
  id: number; kind: Kind; end_year: number | null; seasons: number | null; title: string; year: number | null; genres: string[]; overview: string; quality: number; imdb_rating: number | null; imdb_id: string | null;
  hidden_gem: boolean; runtime: number | null; poster_path: string | null; backdrop_path: string | null; moods: string[]; library: LibraryState;
  match_score?: number | null; why?: string;
};
export type Offer = { name: string; logo: string | null };
export type MovieDetail = Movie & {
  tagline: string; trailer_key: string | null; directors: string[];
  cast: { name: string; character: string; photo: string | null }[]; language: string; tmdb_id: number | null;
  watch: { region: string; available_data: boolean; link: string | null; flatrate: Offer[]; free: Offer[]; ads: Offer[]; rent: Offer[]; buy: Offer[] };
  similar: Movie[];
};
export type TmdbHit = { tmdb_id: number; kind: Kind; title: string; year: number | null; poster_path: string | null };
export type MoreResults = { more: TmdbHit[]; warning: string | null };
export type Counted = { id: string; label: string; count: number };
export type Options = { moods: { id: string; label: string }[]; tastes: string[]; genres: Counted[]; industries: Counted[]; ratings: Counted[]; lengths: Counted[]; services: Counted[] };
export type Ratings = { running: boolean; auto: boolean; checked_at: string | null; changed: number | null; error: string | null };
export type Preferences = { tastes: string[]; region: string; services: string[] };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(API + path, { ...init, headers: init?.body ? { 'Content-Type': 'application/json' } : undefined });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new Error('MovieBox is not running. Type moviebox in your terminal, then try again.');
  }
  if (!r.ok) {
    const detail = (await r.json().catch(() => null))?.detail;
    throw new Error(typeof detail === 'string' ? detail : `Something went wrong (${r.status})`);
  }
  return r.json();
}

const send = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  checkIn: () => request('/health').catch(() => {}),
  options: (p: Record<string, string>, signal: AbortSignal) => request<Options>(`/options?${new URLSearchParams(p)}`, { signal }),
  recommendations: (p: Record<string, string>, signal: AbortSignal) =>
    request<{ results: Movie[] }>(`/recommendations?${new URLSearchParams(p)}`, { signal }),
  movie: (id: string) => request<MovieDetail>(`/movies/${encodeURIComponent(id)}`),
  search: (q: string, signal: AbortSignal) => request<{ results: Movie[]; guess: boolean }>(`/search?q=${encodeURIComponent(q)}`, { signal }),
  searchMore: (q: string, signal: AbortSignal) => request<MoreResults>(`/search/more?q=${encodeURIComponent(q)}`, { signal }),
  addFromTmdb: (kind: Kind, id: number) => request<{ id: number }>(`/movies/from-tmdb/${kind}/${id}`, send('POST')),
  library: () => request<{ results: Movie[] }>('/library'),
  updateLibrary: (id: number, change: Partial<LibraryState>) => 
    request<LibraryState>(`/library/${id}`, send('PUT', change)).then((state) => { noteReaction(id, state); return state; }),
  ratings: () => request<Ratings>('/ratings'),
  refreshRatings: () => request<Ratings>('/ratings/refresh', send('POST')),
  autoRatings: (auto: boolean) => request<Ratings>('/ratings', send('PUT', { auto })),
  preferences: () => request<Preferences>('/preferences'),
  updatePreferences: (change: Partial<Preferences>) => request<Preferences>('/preferences', send('PUT', change)),
};

export const image = (path: string, size: 'w92' | 'w185' | 'w342' | 'w500' | 'w1280') => `https://image.tmdb.org/t/p/${size}${path}`;
export const href = (m: { kind: Kind; id: number }) => `${m.kind === 'series' ? '/series/title' : '/movie'}/?id=${m.id}`;
export function facts(m: Movie) {
  if (m.kind === 'film') return [m.year, m.runtime && `${m.runtime} min`].filter(Boolean).join(', ');
  const years = m.end_year && m.end_year !== m.year ? `${m.year} to ${m.end_year}` : m.end_year ? m.year : m.year && `since ${m.year}`;
  return [years, m.seasons && `${m.seasons} season${m.seasons > 1 ? 's' : ''}`].filter(Boolean).join(', ').replace(/^since/, 'Since');
}
export const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong');
