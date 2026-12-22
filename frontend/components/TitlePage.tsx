'use client';
import { useSearchParams } from 'next/navigation';
import { Suspense, useCallback, useEffect, useState } from 'react';
import LibraryActions from './LibraryActions';
import MovieCard from './MovieCard';
import Poster from './Poster';
import WhereToWatch from './WhereToWatch';
import { api, facts, image, message, type MovieDetail } from '@/lib/api';
import { MOOD_IDS, useMood } from '@/lib/mood';

function TitleDetail({ id }: { id: string }) {
  const [movie, setMovie] = useState<MovieDetail | null>(null);
  const [error, setError] = useState('');
  useMood(movie?.moods.find((m) => MOOD_IDS.includes(m)) ?? 'any');

  const load = useCallback(() => api.movie(id).then(setMovie).catch((e) => setError(message(e))), [id]);
  useEffect(() => { load(); }, [load]);

  if (error && !movie) return <p role="alert" className="py-16 text-lg font-semibold">{error}</p>;
  if (!movie) return <p className="py-16">Loading...</p>;

  return (
    <>
      {movie.backdrop_path && <img src={image(movie.backdrop_path, 'w1280')} alt="" className="aspect-[1.85] w-full bg-wash object-cover md:aspect-[2.39]" />}
      <section className="mt-8 grid gap-8 md:grid-cols-[1fr_240px] md:gap-14">
        <div className="min-w-0">
          <h1 className="voice break-words text-[clamp(2.5rem,7vw,6rem)]">{movie.title}</h1>
          <p className="mt-5 text-lg">
            {facts(movie)}{movie.directors.length > 0 && `, ${movie.kind === 'series' ? 'created' : 'directed'} by ${movie.directors.join(' and ')}`}
          </p>
          <p className="text-soft">{movie.genres.join(', ')}{movie.kind === 'series' && movie.runtime && `, about ${movie.runtime} min an episode`}</p>
          {movie.imdb_rating != null && movie.imdb_id && (
            <p className="mt-1"><a className="link" href={`https://www.imdb.com/title/${movie.imdb_id}/`} target="_blank" rel="noreferrer">IMDb <span className="font-bold">{movie.imdb_rating.toFixed(1)}</span></a></p>
          )}
          <div className="mt-7"><LibraryActions large id={movie.id} title={movie.title} value={movie.library} onChange={(library) => setMovie({ ...movie, library })} /></div>
          {movie.tagline && <p className="mt-9 max-w-prose text-xl font-semibold">{movie.tagline}</p>}
          <p className="mt-4 max-w-prose text-lg leading-relaxed">{movie.overview}</p>
        </div>
        <div className="hidden md:block"><Poster title={movie.title} path={movie.poster_path} size="w500" /></div>
      </section>

      {error && <p role="alert" className="mt-6 font-semibold">{error}</p>}
      <WhereToWatch watch={movie.watch} onRegion={(region) => { setError(''); api.updatePreferences({ region }).then(load).catch((e) => setError(message(e))); }} />

      {movie.trailer_key && (
        <section className="mt-16">
          <h2 className="heading">Trailer</h2>
          <iframe className="mt-5 aspect-video w-full max-w-5xl" src={`https://www.youtube-nocookie.com/embed/${movie.trailer_key}`} title={`${movie.title} trailer`} loading="lazy" allow="encrypted-media; picture-in-picture; fullscreen" />
        </section>
      )}

      {movie.cast.length > 0 && (
        <section className="mt-16">
          <h2 className="heading">Cast</h2>
          <ul className="mt-5 grid gap-x-8 gap-y-4 sm:grid-cols-2 lg:grid-cols-4">
            {movie.cast.map((c, i) => (
              <li key={i} className="flex items-center gap-4">
                {c.photo ? <img src={image(c.photo, 'w185')} alt="" loading="lazy" className="h-20 w-16 shrink-0 object-cover" /> : <div className="h-20 w-16 shrink-0 bg-wash" />}
                <div className="min-w-0"><div className="font-semibold">{c.name}</div><div className="text-sm text-soft">{c.character}</div></div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {movie.similar.length > 0 && (
        <section className="mt-16">
          <h2 className="heading">{movie.kind === 'series' ? 'Similar series' : 'Similar films'}</h2>
          <div className="wall mt-6">{movie.similar.slice(0, 5).map((m) => <MovieCard key={m.id} movie={m} />)}</div>
        </section>
      )}
    </>
  );
}

function FromAddress() {
  const id = useSearchParams().get('id') ?? '';
  return <TitleDetail key={id} id={id} />;
}

/** A film or series, chosen by ?id= so that one built page serves them all. */
export default function TitlePage() {
  return <Suspense><FromAddress /></Suspense>;
}
