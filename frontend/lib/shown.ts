import type { LibraryState, Movie } from './api';

/** The list on the discovery page, kept while the app is open so that going back from a film shows all of it, not just the first part. */
type Shown = { address: string; movies: Movie[]; done: boolean };
let shown: Shown | null = null;

export const address = () => window.location.pathname + window.location.search;
export const recall = () => (typeof window !== 'undefined' && shown?.address === address() ? shown : null);
export const remember = (movies: Movie[], done: boolean) => { shown = { address: address(), movies, done }; };
export const extend = (more: Movie[], done: boolean) => { if (shown) shown = { ...shown, movies: [...shown.movies, ...more], done }; };
export const noteReaction = (id: number, library: LibraryState) => {
  if (shown) shown = { ...shown, movies: shown.movies.map((m) => (m.id === id ? { ...m, library } : m)) };
};
