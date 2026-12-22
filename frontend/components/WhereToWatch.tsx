'use client';
import Choice from './Choice';
import { image, type MovieDetail } from '@/lib/api';

const kinds = [['flatrate', 'Stream'], ['free', 'Free'], ['ads', 'Free with ads'], ['rent', 'Rent'], ['buy', 'Buy']] as const;
const regions = ['IN', 'US', 'GB', 'CA', 'AU', 'NZ', 'IE', 'SG', 'AE', 'DE', 'FR', 'ES', 'IT', 'NL', 'SE', 'PT', 'BR', 'MX', 'JP', 'KR', 'ZA'];
const names = new Intl.DisplayNames(['en'], { type: 'region' });

export default function WhereToWatch({ watch, onRegion }: { watch: MovieDetail['watch']; onRegion: (region: string) => void }) {
  const offers = kinds.filter(([k]) => watch[k].length > 0);
  const choices = regions.includes(watch.region) ? regions : [watch.region, ...regions];
  return (
    <section className="mt-16">
      <div className="relative flex flex-wrap items-center gap-x-6 gap-y-3">
        <h2 className="heading">Where to watch</h2>
        <Choice compact label="Country" find="Find a country" value={watch.region} onChange={onRegion} items={choices.map((r) => ({ id: r, label: names.of(r) ?? r }))} />
      </div>
      {!watch.available_data && <p className="mt-4">Availability appears once this is linked to TMDB.</p>}
      {watch.available_data && !offers.length && <p className="mt-4">Not currently listed in {names.of(watch.region)}.</p>}
      {offers.map(([kind, label]) => (
        <div key={kind} className="mt-4 flex flex-wrap items-center gap-3">
          <h3 className="w-28 font-semibold">{label}</h3>
          {watch[kind].map((p) => (
            <span key={p.name} className="flex items-center gap-3 pr-4">
              {p.logo && <img src={image(p.logo, 'w92')} alt="" className="h-10 w-10" />}{p.name}
            </span>
          ))}
        </div>
      ))}
      {watch.link && offers.length > 0 && <a href={watch.link} target="_blank" rel="noreferrer" className="link mt-5 inline-block font-semibold">See links and prices</a>}
    </section>
  );
}
