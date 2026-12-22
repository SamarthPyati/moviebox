'use client';
import Link from 'next/link';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { facts, href, type Movie } from '@/lib/api';
import Poster from './Poster';

const Arrow = ({ back }: { back?: boolean }) => (
  <svg aria-hidden viewBox="0 0 20 48" className={`h-12 w-5 ${back ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="3"><path d="m3 2 14 22L3 46" /></svg>
);

/** Ten seconds of drifting posters that comes to rest on the chosen film, then fades away. Hover, focus or Pause holds it.
    The arrows, a swipe or the arrow keys stop the drift where it is and hand the reel over, for as long as wanted. */
export default function Marquee({ chosen, others, onDone }: { chosen: Movie; others: Movie[]; onDone: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const view = useRef<HTMLDivElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const [paused, setPaused] = useState(false);
  const [centre, setCentre] = useState<number | null>(null); // the film in the middle once handed over, null while drifting
  const target = useRef(0);
  const from = useRef(0);
  const settle = useRef<ReturnType<typeof setTimeout>>(undefined);
  const after = others.slice(9, 12); // so the strip does not run out beside the chosen film
  const reel = [...others.slice(0, 9), chosen, ...after];
  const manual = centre !== null;
  const film = manual ? reel[centre] : null;

  useEffect(() => { box.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); return () => clearTimeout(settle.current); }, []);

  const clamp = (i: number) => Math.min(Math.max(i, 0), reel.length - 1);
  function pitch() { // distance from one poster to the next
    const [a, b] = strip.current!.children as unknown as HTMLElement[];
    return b ? b.offsetLeft - a.offsetLeft : a.offsetWidth;
  }

  function turn(step: number) {
    if (manual) {
      target.current = clamp(target.current + step);
      view.current!.scrollTo({ left: target.current * pitch(), behavior: 'smooth' });
      return;
    }
    const drift = -new DOMMatrix(getComputedStyle(strip.current!).transform).m41;
    const poster = (strip.current!.children[0] as HTMLElement).offsetWidth;
    from.current = drift + (view.current!.clientWidth - poster) / 2;
    const middle = clamp(Math.round(from.current / pitch()));
    target.current = clamp(middle + step);
    setCentre(middle);
  }

  useLayoutEffect(() => { // take over from the animation without a jump
    if (!manual) return;
    view.current!.scrollLeft = from.current;
    view.current!.scrollTo({ left: target.current * pitch(), behavior: 'smooth' });
  }, [manual]);

  function onScroll() {
    if (!manual) return;
    const middle = clamp(Math.round(view.current!.scrollLeft / pitch()));
    setCentre(middle);
    clearTimeout(settle.current);
    settle.current = setTimeout(() => { target.current = middle; view.current?.setAttribute('data-settled', ''); }, 160);
  }

  return (
    <div ref={box} role="group" aria-label="Your surprise picks" data-paused={paused} data-manual={manual || undefined}
      className="marquee absolute inset-0 flex flex-col justify-center gap-4"
      onKeyDown={(e) => { const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (step) { e.preventDefault(); turn(step); } }}
      onAnimationEnd={(e) => { if (e.target === e.currentTarget) onDone(); }}>
      <div className="relative">
        <div ref={view} onScroll={onScroll} onPointerDown={(e) => { if (!manual && e.pointerType === 'touch') turn(0); }} className="marquee-view">
          <div ref={strip} className="marquee-strip" style={{ '--after': after.length } as React.CSSProperties}>
            {reel.map((m, i) => (
              <Link key={m.id} href={href(m)} draggable={false} aria-label={m.title} data-chosen={m === chosen || undefined} data-centre={i === centre || undefined}
                className="frame w-[var(--poster)] shrink-0"><Poster title={m.title} path={m.poster_path} eager /></Link>
            ))}
          </div>
        </div>
        <button aria-label="Previous film" disabled={centre === 0} onClick={() => turn(-1)} className="turn left-0 justify-start"><Arrow back /></button>
        <button aria-label="Next film" disabled={centre === reel.length - 1} onClick={() => turn(1)} className="turn right-0 justify-end"><Arrow /></button>
      </div>
      <p aria-live="polite" className="min-h-[3.25rem] px-6 text-center">
        {film && <><Link href={href(film)} className="font-bold hover:underline">{film.title}</Link><span className="block text-sm text-soft">{facts(film)}{film.imdb_rating != null && `, IMDb ${film.imdb_rating.toFixed(1)}`}</span></>}
      </p>
      <div className="flex justify-center gap-6">
        {!manual && <button onClick={() => setPaused(!paused)} className="act">{paused ? 'Play' : 'Pause'}</button>}
        <button onClick={onDone} className="act">Skip to my pick</button>
      </div>
    </div>
  );
}
