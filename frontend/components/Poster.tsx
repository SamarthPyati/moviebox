import { image } from '@/lib/api';

export default function Poster({ title, path, size = "w342", eager }: { eager?: boolean; title: string; path: string | null; size?: 'w92' | 'w342' | 'w500' }) {
  if (path) return <img src={image(path, size)} alt="" loading={eager ? "eager" : "lazy"} className="aspect-[2/3] w-full bg-wash object-cover" />;
  return (
    <div aria-hidden className="flex aspect-[2/3] w-full items-end overflow-hidden bg-ink p-3 text-ground">
      {size !== 'w92' && <span className="voice line-clamp-5 text-2xl">{title}</span>}
    </div>
  );
}
