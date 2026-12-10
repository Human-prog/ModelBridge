/**
 * ModelBridge Design Tokens
 * Single source of truth for all design decisions.
 * Compatible with Tailwind CSS, CSS-in-JS, and Figma Tokens plugin.
 */

export const tokens = {
  // Color primitives (OKLCH for perceptual uniformity)
  color: {
    brand: {
      50: 'oklch(0.95 0.05 145)',
      100: 'oklch(0.90 0.08 145)',
      200: 'oklch(0.82 0.10 145)',
      300: 'oklch(0.72 0.12 145)',
      400: 'oklch(0.63 0.14 145)',
      500: 'oklch(0.55 0.15 145)',  // Primary accent
      600: 'oklch(0.48 0.16 145)',
      700: 'oklch(0.40 0.14 145)',
      800: 'oklch(0.32 0.11 145)',
      900: 'oklch(0.25 0.08 145)',
      950: 'oklch(0.18 0.05 145)',
    },
    neutral: {
      0: 'oklch(1 0 0)',
      50: 'oklch(0.98 0 0)',
      100: 'oklch(0.96 0 0)',
      200: 'oklch(0.92 0 0)',
      300: 'oklch(0.87 0 0)',
      400: 'oklch(0.70 0 0)',
      500: 'oklch(0.55 0 0)',
      600: 'oklch(0.44 0 0)',
      700: 'oklch(0.35 0 0)',
      800: 'oklch(0.27 0 0)',
      900: 'oklch(0.15 0 0)',
      950: 'oklch(0.08 0 0)',
    },
    success: {
      50: 'oklch(0.95 0.05 150)',
      500: 'oklch(0.55 0.15 150)',
      600: 'oklch(0.48 0.14 150)',
      700: 'oklch(0.40 0.12 150)',
    },
    warning: {
      50: 'oklch(0.97 0.05 85)',
      500: 'oklch(0.70 0.15 85)',
      600: 'oklch(0.62 0.16 85)',
      700: 'oklch(0.52 0.14 85)',
    },
    danger: {
      50: 'oklch(0.95 0.05 25)',
      500: 'oklch(0.55 0.20 25)',
      600: 'oklch(0.48 0.18 25)',
      700: 'oklch(0.40 0.15 25)',
    },
  },

  // Semantic color aliases (light mode defaults)
  semantic: {
    light: {
      bg: {
        primary: '{color.neutral.50}',
        secondary: '{color.neutral.100}',
        tertiary: '{color.neutral.0}',
        inverse: '{color.neutral.950}',
      },
      text: {
        primary: '{color.neutral.950}',
        secondary: '{color.neutral.600}',
        tertiary: '{color.neutral.400}',
        inverse: '{color.neutral.50}',
        accent: '{color.brand.600}',
        accentHover: '{color.brand.700}',
      },
      border: {
        primary: '{color.neutral.200}',
        secondary: '{color.neutral.300}',
        focus: '{color.brand.500}',
        error: '{color.danger.500}',
      },
      accent: {
        primary: '{color.brand.600}',
        hover: '{color.brand.700}',
        active: '{color.brand.800}',
        subtle: '{color.brand.100}',
        subtleHover: '{color.brand.200}',
      },
      success: {
        primary: '{color.success.600}',
        subtle: '{color.success.50}',
      },
      warning: {
        primary: '{color.warning.600}',
        subtle: '{color.warning.50}',
      },
      danger: {
        primary: '{color.danger.600}',
        subtle: '{color.danger.50}',
      },
      overlay: {
        backdrop: 'rgba(0, 0, 0, 0.5)',
        modal: '{color.neutral.0}',
      },
    },
    dark: {
      bg: {
        primary: '{color.neutral.950}',
        secondary: '{color.neutral.900}',
        tertiary: '{color.neutral.800}',
        inverse: '{color.neutral.50}',
      },
      text: {
        primary: '{color.neutral.50}',
        secondary: '{color.neutral.400}',
        tertiary: '{color.neutral.500}',
        inverse: '{color.neutral.950}',
        accent: '{color.brand.500}',
        accentHover: '{color.brand.400}',
      },
      border: {
        primary: '{color.neutral.700}',
        secondary: '{color.neutral.600}',
        focus: '{color.brand.400}',
        error: '{color.danger.400}',
      },
      accent: {
        primary: '{color.brand.500}',
        hover: '{color.brand.400}',
        active: '{color.brand.300}',
        subtle: 'oklch(0.25 0.08 145 / 0.5)',
        subtleHover: 'oklch(0.30 0.10 145 / 0.6)',
      },
      success: {
        primary: '{color.success.500}',
        subtle: 'oklch(0.55 0.15 150 / 0.15)',
      },
      warning: {
        primary: '{color.warning.500}',
        subtle: 'oklch(0.70 0.15 85 / 0.15)',
      },
      danger: {
        primary: '{color.danger.500}',
        subtle: 'oklch(0.55 0.20 25 / 0.15)',
      },
      overlay: {
        backdrop: 'rgba(0, 0, 0, 0.7)',
        modal: '{color.neutral.900}',
      },
    },
  },

  // Spacing scale (4px base)
  space: {
    0: '0',
    1: '0.25rem',  // 4px
    2: '0.5rem',   // 8px
    3: '0.75rem',  // 12px
    4: '1rem',     // 16px
    5: '1.25rem',  // 20px
    6: '1.5rem',   // 24px
    7: '1.75rem',  // 28px
    8: '2rem',     // 32px
    10: '2.5rem',  // 40px
    12: '3rem',    // 48px
    16: '4rem',    // 64px
    20: '5rem',    // 80px
    24: '6rem',    // 96px
  },

  // Typography
  fontFamily: {
    sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'sans-serif'],
    mono: ['JetBrains Mono', 'Fira Code', 'ui-monospace', 'monospace'],
  },
  fontSize: {
    xs: ['0.75rem', { lineHeight: '1rem' }],      // 12px
    sm: ['0.875rem', { lineHeight: '1.25rem' }],  // 14px
    base: ['1rem', { lineHeight: '1.5rem' }],     // 16px
    lg: ['1.125rem', { lineHeight: '1.75rem' }],  // 18px
    xl: ['1.25rem', { lineHeight: '1.75rem' }],   // 20px
    '2xl': ['1.5rem', { lineHeight: '2rem' }],    // 24px
    '3xl': ['1.875rem', { lineHeight: '2.25rem' }], // 30px
    '4xl': ['2.25rem', { lineHeight: '2.5rem' }],   // 36px
  },
  fontWeight: {
    normal: '400',
    medium: '500',
    semibold: '600',
    bold: '700',
  },
  letterSpacing: {
    tight: '-0.02em',
    normal: '0',
    wide: '0.02em',
    wider: '0.04em',
  },

  // Border radius
  borderRadius: {
    none: '0',
    sm: '0.25rem',   // 4px
    md: '0.5rem',    // 8px
    lg: '0.75rem',   // 12px
    xl: '1rem',      // 16px
    '2xl': '1.5rem', // 24px
    full: '9999px',
  },

  // Shadows
  boxShadow: {
    xs: '0 1px 2px rgba(0, 0, 0, 0.05)',
    sm: '0 1px 3px rgba(0, 0, 0, 0.1), 0 1px 2px rgba(0, 0, 0, 0.06)',
    md: '0 4px 6px rgba(0, 0, 0, 0.1), 0 2px 4px rgba(0, 0, 0, 0.06)',
    lg: '0 10px 15px rgba(0, 0, 0, 0.1), 0 4px 6px rgba(0, 0, 0, 0.05)',
    xl: '0 20px 25px rgba(0, 0, 0, 0.15), 0 10px 10px rgba(0, 0, 0, 0.04)',
    inner: 'inset 0 2px 4px rgba(0, 0, 0, 0.06)',
    focus: '0 0 0 3px {color.brand.500 / 0.4}',
  },

  // Transitions
  transition: {
    fast: '150ms cubic-bezier(0.4, 0, 0.2, 1)',
    normal: '200ms cubic-bezier(0.4, 0, 0.2, 1)',
    slow: '300ms cubic-bezier(0.4, 0, 0.2, 1)',
  },

  // Z-index scale
  zIndex: {
    hide: '-1',
    base: '0',
    dropdown: '100',
    sticky: '200',
    fixed: '300',
    modalBackdrop: '400',
    modal: '500',
    popover: '600',
    tooltip: '700',
    toast: '800',
  },

  // Breakpoints
  breakpoint: {
    sm: '640px',
    md: '768px',
    lg: '1024px',
    xl: '1280px',
    '2xl': '1536px',
  },

  // Container max widths
  container: {
    sm: '640px',
    md: '768px',
    lg: '1024px',
    xl: '1280px',
    '2xl': '1536px',
    full: '100%',
  },
} as const;

export type Tokens = typeof tokens;

// CSS-in-JS helper for runtime theming
export function createThemeVars(mode: 'light' | 'dark' = 'dark'): Record<string, string> {
  const semantic = tokens.semantic[mode];
  const vars: Record<string, string> = {};

  // Flatten semantic tokens to CSS custom properties
  function flatten(obj: Record<string, any>, prefix = ''): void {
    for (const [key, value] of Object.entries(obj)) {
      const newKey = prefix ? `${prefix}-${key}` : key;
      if (typeof value === 'object' && value !== null) {
        flatten(value, newKey);
      } else {
        vars[`--${newKey}`] = String(value);
      }
    }
  }

  flatten(semantic);
  return vars;
}

export default tokens;