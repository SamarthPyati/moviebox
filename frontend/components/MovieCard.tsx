'use client';
import Link from 'next/link';
import { useState } from 'react';
import { facts, href, type LibraryState, type Movie } from '@/lib/api';
import LibraryActions from './LibraryActions';
import Poster from './Poster';

/** `still` leaves a card out of view transitions, which get slow with a hundred moving parts. */
export default function MovieCard({ movie, onChange, still }: { movie: Movie; still?: boolean; onChange?: (s: LibraryState) => void }) {
  const [state, setState] = useState(movie.library);
  const match = movie.match_score != null && `${movie.match_score}% match`;
  return (
    <article style={still ? undefined : { viewTransitionName: `film-${movie.id}` }} className="flex flex-col">
      <Link href={href(movie)} aria-hidden tabIndex={-1} className={`frame ${state.skipped ? 'opacity-30' : ''}`}>
        <Poster title={movie.title} path={movie.poster_path} />
      </Link>
      <h3 className="mt-3 font-bold leading-snug"><Link href={href(movie)} className="hover:underline">{movie.title}</Link></h3>
      <p className="text-sm text-soft">{facts(movie)}</p>
      {movie.imdb_rating != null && <p className="text-sm"><span className="text-soft">IMDb</span> <span className="font-bold">{movie.imdb_rating.toFixed(1)}</span></p>}
      {(match || movie.hidden_gem) && <p className="text-sm font-semibold text-accent">{[match, movie.hidden_gem && 'hidden gem'].filter(Boolean).join(', ')}</p>}
      {movie.why && <p className="mt-2 text-sm leading-snug text-soft">{movie.why}</p>}
      <div className="mt-auto pt-1"><LibraryActions id={movie.id} title={movie.title} value={state} onChange={(s) => { setState(s); onChange?.(s); }} /></div>
    </article>
  );
}
