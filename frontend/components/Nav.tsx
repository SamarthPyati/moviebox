'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

const links = [
  { href: '/', label: 'Films', under: '/movie/' },
  { href: '/series/', label: 'Series', under: '/series/' },
  { href: '/library/', label: 'Library', under: '/library/' },
];

export default function Nav() {
  const path = usePathname().replace(/\/?$/, '/');
  return (
    <nav className="flex gap-6">
      {links.map(({ href, label, under }) => {
        const here = path === href || path.startsWith(under);
        return <Link key={href} href={href} aria-current={here ? 'page' : undefined} className={`act !text-base ${here ? 'act-on' : ''}`}>{label}</Link>;
      })}
    </nav>
  );
}
