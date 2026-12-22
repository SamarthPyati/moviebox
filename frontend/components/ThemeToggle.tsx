'use client';
import { useEffect, useState } from 'react';

type Theme = 'light' | 'dark';

export default function ThemeToggle() {
  const [theme, setTheme] = useState<Theme | null>(null);

  function show(next: Theme) {
    document.documentElement.dataset.theme = next;
    setTheme(next);
  }

  useEffect(() => {
    setTheme(document.documentElement.dataset.theme as Theme);
    // Follow the system until a theme is chosen here.
    const system = window.matchMedia('(prefers-color-scheme: light)');
    const follow = () => { if (!localStorage.getItem('theme')) show(system.matches ? 'light' : 'dark'); };
    system.addEventListener('change', follow);
    return () => system.removeEventListener('change', follow);
  }, []);

  const next = theme === 'light' ? 'dark' : 'light';
  return (
    <button aria-label={`Switch to ${next} theme`} title={`Switch to ${next} theme`} onClick={() => { localStorage.setItem('theme', next); show(next); }}
      className="grid h-11 w-11 place-content-center transition-transform duration-300 hover:scale-110 active:scale-90">
      <svg aria-hidden viewBox="0 0 24 24" className="h-6 w-6" style={{ transition: 'rotate var(--room) var(--settle)', rotate: theme === 'light' ? '180deg' : '0deg' }}>
        <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="2" /><path fill="currentColor" d="M12 3a9 9 0 0 1 0 18z" />
      </svg>
    </button>
  );
}
