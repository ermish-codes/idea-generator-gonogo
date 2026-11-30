/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        'bg-base': 'var(--bg-base)',
        'bg-surface': 'var(--bg-surface)',
        'bg-elevated': 'var(--bg-elevated)',
        'bg-hover': 'var(--bg-hover)',
        'border-subtle': 'var(--border-subtle)',
        'border-strong': 'var(--border-strong)',
        'text-primary': 'var(--text-primary)',
        'text-secondary': 'var(--text-secondary)',
        'text-muted': 'var(--text-muted)',
        accent: 'var(--accent)',
        'accent-hover': 'var(--accent-hover)',
        'accent-blue': 'var(--accent-blue)',
        'verdict-go': 'var(--verdict-go)',
        'verdict-pivot': 'var(--verdict-pivot)',
        'verdict-nogo': 'var(--verdict-nogo)',
        'verdict-insufficient': 'var(--verdict-insufficient)',
        'score-good': 'var(--score-good)',
        'score-mid': 'var(--score-mid)',
        'score-low': 'var(--score-low)',
      },
    },
  },
  plugins: [],
};
