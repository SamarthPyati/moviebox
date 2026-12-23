'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { api, href, message, type Kind, type MoreResults, type Movie, type TmdbHit } from '@/lib/api';
import Poster from './Poster';

const row = 'flex w-full items-center gap-4 px-4 py-2 text-left hover:bg-wash focus-visible:bg-wash disabled:opacity-60';

function Row({ kind, title, year, poster }: { kind: Kind; title: string; year: number | null; poster: string | null }) {
  return (
    <>
      <span className="w-9 shrink-0"><Poster title={title} path={poster} size="w92" /></span>
      <span><span className="font-semibold">{title}</span> {year && <span className="text-soft">({year})</span>}{kind === 'series' && <span className="text-soft"> series</span>}</span>
    </>
  );
}

export default function Search() {
  const router = useRouter();
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState<Movie[] | null>(null);
  const [guess, setGuess] = useState(false); // nothing has that title, so found holds similar ones
  const [extra, setExtra] = useState<MoreResults | null>(null); // from TMDB, slower, so shown when it arrives
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState('');

  function close() { setOpen(false); setQuery(''); input.current?.blur(); }

  useEffect(() => {
    setExtra(null);
    setError('');
    if (query.trim().length < 2) return setFound(null);
    const abort = new AbortController();
    let more: ReturnType<typeof setTimeout>;
    const timer = setTimeout(() => {
      const failed = (e: unknown) => { if (!abort.signal.aborted) setError(message(e)); };
      api.search(query, abort.signal).then((d) => { setFound(d.results); setGuess(d.guess); }).catch(failed);
      more = setTimeout(() => { api.searchMore(query, abort.signal).then(setExtra).catch(failed); }, 200);
    }, 80);
    return () => { clearTimeout(timer); clearTimeout(more); abort.abort(); };
  }, [query]);

  useEffect(() => {
    const outside = (e: Event) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const slash = (e: KeyboardEvent) => {
      if (e.key === '/' && !(e.target as HTMLElement).closest('input, select, textarea')) { e.preventDefault(); input.current?.focus(); }
    };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('focusin', outside);
    document.addEventListener('keydown', slash);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('focusin', outside);
      document.removeEventListener('keydown', slash);
    };
  }, []);

  async function add({ kind, tmdb_id }: TmdbHit) {
    setAdding(true);
    setError('');
    try {
      router.push(href({ kind, id: (await api.addFromTmdb(kind, tmdb_id)).id }));
      close();
    } catch (e) {
      setError(message(e));
    } finally {
      setAdding(false);
    }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (guess && !extra && !error) return; // TMDB may have the exact title, so wait for it before opening a guess
    if (found?.length && !(guess && extra?.more.length)) { router.push(href(found[0])); close(); }
    else if (extra?.more.length) add(extra.more[0]);
  }

  const showing = open && query.trim().length >= 2;
  return (
    <div ref={box} className="relative" onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); /* or Chrome clears the text */ setOpen(false); input.current?.focus(); } }}>
      <form role="search" onSubmit={submit}>
        <input ref={input} type="search" aria-label="Search films and series" placeholder="Search films and series" maxLength={200} value={query}
          onFocus={() => setOpen(true)} onChange={(e) => { setQuery(e.target.value); setOpen(true); }} className="field w-full text-lg" />
      </form>
      {showing && (
        <div className="unfold absolute inset-x-0 top-full z-20 max-h-[70vh] overflow-y-auto bg-ground pb-2 outline outline-2 outline-ink">
          {!found && !error && <p className="px-4 py-3 text-soft">Searching...</p>}
          {error && <p role="alert" className="px-4 py-3 font-semibold">{error}</p>}
          {guess && !!found?.length && <p className="px-4 pb-1 pt-3 text-sm text-soft">Nothing in your catalogue has exactly that title. Did you mean:</p>}
          {found?.map((m) => <Link key={m.id} href={href(m)} onClick={close} className={row}><Row kind={m.kind} title={m.title} year={m.year} poster={m.poster_path} /></Link>)}
          {!!extra?.more.length && <p className="px-4 pb-1 pt-4 text-sm text-soft">Not in your catalogue yet. Open one to add it.</p>}
          {extra?.more.map((m) => <button key={m.kind + m.tmdb_id} disabled={adding} onClick={() => add(m)} className={row}><Row kind={m.kind} title={m.title} year={m.year} poster={m.poster_path} /></button>)}
          {found && !extra && !error && <p className="px-4 py-2 text-sm text-soft">Looking for more on TMDB...</p>}
          {extra?.warning && <p className="px-4 py-2 text-sm">{extra.warning}, so this only covers your catalogue.</p>}
          {found && extra && !found.length && !extra.more.length && <p className="px-4 py-3">Nothing with that title. Check the spelling or try fewer words.</p>}
        </div>
      )}
    </div>
  );
}
