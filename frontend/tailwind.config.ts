import type { Config } from 'tailwindcss';

export default {
  content: ['./app/**/*.{ts,tsx}', './components/**/*.{ts,tsx}'],
  theme: {
    extend: {
      // Set per mood in globals.css
      colors: { ground: 'var(--ground)', ink: 'var(--ink)', soft: 'var(--soft)', faint: 'var(--faint)', wash: 'var(--wash)', accent: 'var(--accent)' },
      fontFamily: { sans: ['var(--font-text)', 'system-ui', 'sans-serif'], display: ['var(--font-display)', 'var(--font-text)', 'sans-serif'] },
    },
  },
  plugins: [],
} satisfies Config;
