'use client';
import Link from 'next/link';
import { useState } from 'react';
import { facts, href, image, type LibraryState, type Movie } from '@/lib/api';
import LibraryActions from './LibraryActions';

/** The top pick, shown as a widescreen still. */
export default function LeadFilm({ movie, onChange }: { movie: Movie; onChange: (s: LibraryState) => void }) {
  const [state, setState] = useState(movie.library);
  return (
    <article style={{ viewTransitionName: `film-${movie.id}` }} className="grid gap-6 lg:grid-cols-[1.9fr_1fr] lg:items-end lg:gap-10">
      <Link href={href(movie)} aria-hidden tabIndex={-1} className={`frame ${state.skipped ? 'opacity-30' : ''}`}>
        <img src={image(movie.backdrop_path!, 'w1280')} alt="" className="aspect-[1.85] w-full bg-wash object-cover" />
      </Link>
      <div className="min-w-0">
        <h2 className="voice hyphens-auto break-words text-[clamp(1.75rem,8.5vw,2.25rem)] md:text-5xl"><Link href={href(movie)} className="hover:underline">{movie.title}</Link></h2>
        <p className="mt-3 text-soft">{facts(movie)}, {movie.genres.slice(0, 2).join(' and ').toLowerCase()}</p>
        {movie.imdb_rating != null && <p className="mt-1"><span className="text-soft">IMDb</span> <span className="font-bold">{movie.imdb_rating.toFixed(1)}</span></p>}
        <p className="mt-4 line-clamp-4 leading-relaxed">{movie.overview}</p>
        {movie.why && <p className="mt-4 font-semibold">{movie.match_score != null && `${movie.match_score}% match. `}{movie.why}</p>}
        <div className="mt-6"><LibraryActions large id={movie.id} title={movie.title} value={state} onChange={(s) => { setState(s); onChange(s); }} /></div>
      </div>
    </article>
  );
}
