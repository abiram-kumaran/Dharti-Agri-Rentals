import type { Config } from 'tailwindcss'
import { dhartiTheme } from '../docs/ui/tailwind.theme.snippet'

export default {
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],
  theme: {
    extend: dhartiTheme,
  },
  plugins: [],
} satisfies Config
