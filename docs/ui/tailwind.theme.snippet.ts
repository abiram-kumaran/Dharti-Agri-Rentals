// Tailwind 3.4 theme configuration snippet for Dharti Agri Rentals
// Copy the entire theme object into your tailwind.config.ts extend section

export const dhartiTheme = {
  colors: {
    // Core palette
    primary: {
      DEFAULT: 'hsl(209 74% 23%)', // #0F3C65 Midnight Blue
      foreground: 'hsl(49 100% 86%)', // #FFF2BA Buttermilk
    },
    secondary: {
      DEFAULT: 'hsl(49 100% 86%)', // #FFF2BA Buttermilk
      foreground: 'hsl(209 74% 23%)',
    },
    background: 'hsl(46 45% 94%)', // #F7F4EA Warm Cream
    foreground: 'hsl(212 39% 13%)', // #14202E
    card: {
      DEFAULT: 'hsl(0 0% 100%)', // White
      foreground: 'hsl(212 39% 13%)',
    },
    muted: {
      DEFAULT: 'hsl(46 25% 86%)',
      foreground: 'hsl(212 20% 38%)',
    },
    border: 'hsl(46 25% 86%)',
    input: 'hsl(46 25% 86%)',
    destructive: {
      DEFAULT: 'hsl(6 63% 46%)',
      foreground: 'hsl(0 0% 100%)',
    },

    // Status colors
    success: 'hsl(154 46% 34%)',
    warning: 'hsl(43 76% 57%)',

    // Chart colors
    chart: {
      midnight: 'hsl(209 74% 23%)',
      periwinkle: 'hsl(240 15% 56%)',
      terracotta: 'hsl(20 68% 54%)',
      butter: 'hsl(46 86% 70%)',
      rose: 'hsl(348 73% 73%)',
      teal: 'hsl(169 48% 53%)',
    },
  },
  fontFamily: {
    display: [
      'Instrument Serif',
      'Noto Serif Devanagari',
      'serif',
    ],
    sans: [
      'Plus Jakarta Sans',
      'Noto Sans Devanagari',
      'sans-serif',
    ],
  },
  borderRadius: {
    pill: '9999px',
    lg: '1rem',
    md: '0.5rem',
    sm: '0.375rem',
  },
  spacing: {
    xs: '0.25rem',
    sm: '0.5rem',
    md: '0.75rem',
    lg: '1rem',
    xl: '1.5rem',
    '2xl': '2rem',
    '3xl': '2.5rem',
    '4xl': '3rem',
  },
  boxShadow: {
    soft: '0 1px 2px rgba(15, 60, 101, 0.04)',
    md: '0 8px 24px rgba(15, 60, 101, 0.06)',
    DEFAULT: '0 1px 2px rgba(15, 60, 101, 0.04)',
  },
  fontSize: {
    xs: ['0.75rem', '1rem'],
    sm: ['0.875rem', '1.25rem'],
    base: ['1rem', '1.5rem'],
    lg: ['1.125rem', '1.75rem'],
    xl: ['1.25rem', '1.75rem'],
    '2xl': ['1.5rem', '2rem'],
    '3xl': ['1.875rem', '2.25rem'],
    '4xl': ['2.25rem', '2.75rem'],
  },
  screens: {
    xs: '360px',
    sm: '640px',
    md: '768px',
    lg: '1024px',
    xl: '1280px',
    '2xl': '1536px',
  },
}
