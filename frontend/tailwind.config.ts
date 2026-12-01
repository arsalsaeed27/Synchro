import type { Config } from 'tailwindcss';
import defaultTheme from 'tailwindcss/defaultTheme';

// Design tokens from docs/spec/FRONTEND.md. Dark theme only.
// Red / amber / green are reserved for traffic state.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: '#0E1116',
        header: '#12161C',
        panel: '#161B22',
        raised: '#1F252D',
        border: '#262D36',
        text: '#E6EDF3',
        muted: '#9AA4B2',
        accent: '#F2A93B',
        good: { DEFAULT: '#3FB950', light: '#56D364' },
        bad: { DEFAULT: '#F85149', light: '#FF7B72' },
        info: '#79C0FF',
      },
      fontFamily: {
        heading: ['"Space Grotesk"', ...defaultTheme.fontFamily.sans],
        sans: ['Inter', ...defaultTheme.fontFamily.sans],
      },
      borderRadius: {
        DEFAULT: '8px',
        lg: '10px',
        xl: '12px',
      },
      minHeight: {
        touch: '44px',
      },
    },
  },
  plugins: [],
} satisfies Config;
