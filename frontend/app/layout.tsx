import type { Metadata } from 'next';
import { Anybody, Hanken_Grotesk } from 'next/font/google';
import Link from 'next/link';
import CheckIn from '@/components/CheckIn';
import Nav from '@/components/Nav';
import Search from '@/components/Search';
import ThemeToggle from '@/components/ThemeToggle';
import './globals.css';

// Other alphabets are still there, but only downloaded when a title needs them.
const display = Anybody({ subsets: ['latin'], axes: ['wdth'], variable: '--font-display' });
const text = Hanken_Grotesk({ subsets: ['latin'], variable: '--font-text' });

export const metadata: Metadata = { title: "Samarth Pyati's MovieBox", description: 'Find a film or series to fit your mood.' };

// Runs before the page is drawn, so a saved theme never flashes the wrong one.
const themeScript = `(()=>{let t;try{t=localStorage.getItem('theme')}catch{}document.documentElement.dataset.theme=t==='light'||t==='dark'?t:matchMedia('(prefers-color-scheme: light)').matches?'light':'dark'})()`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={`${display.variable} ${text.variable}`}>
      <head><link rel="preconnect" href="https://image.tmdb.org" /><script dangerouslySetInnerHTML={{ __html: themeScript }} /></head>
      <body data-mood="any" className="font-sans">
        <div className="mx-auto max-w-[88rem] px-5 md:px-10">
          <header className="grid grid-cols-[1fr_auto] items-center gap-x-8 gap-y-2 py-5 md:grid-cols-[auto_auto_1fr_auto]">
            {/* Credited the way a film is: the maker's name, small, over the title. */}
            <Link href="/" className="byline font-display"><span>Samarth Pyati&rsquo;s</span> <b>MovieBox</b></Link>
            <div className="order-last col-span-2 md:order-none md:col-span-1"><Nav /></div>
            <div className="order-last col-span-2 md:order-none md:col-span-1"><Search /></div>
            <ThemeToggle />
          </header>
          <main>{children}</main>
          <CheckIn />
          <footer className="mt-24 max-w-prose py-8 text-sm text-soft">
            This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability is provided by JustWatch.
            Ratings information courtesy of IMDb (https://www.imdb.com). Used with permission.
          </footer>
        </div>
      </body>
    </html>
  );
}
