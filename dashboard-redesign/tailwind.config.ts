import type { Config } from 'tailwindcss';
import tokens from './src/lib/tokens';

const { color, space, fontFamily, fontSize, fontWeight, letterSpacing, borderRadius, boxShadow, transition, zIndex, breakpoint, container } = tokens;

function resolveToken(value: string): string {
  // Handle token references like {color.brand.500}
  if (value.startsWith('{') && value.endsWith('}')) {
    const path = value.slice(1, -1).split('.');
    let result: any = tokens;
    for (const key of path) {
      result = result?.[key];
    }
    return String(result ?? value);
  }
  return value;
}

function createColorPalette(prefix: string, obj: Record<string, string>) {
  const palette: Record<string, string> = {};
  for (const [key, value] of Object.entries(obj)) {
    palette[key] = resolveToken(value);
  }
  return palette;
}

const config: Config = {
  darkMode: 'class',
  content: [
    './src/**/*.{js,ts,jsx,tsx,mdx}',
    './index.html',
  ],
  theme: {
    extend: {
      colors: {
        // Brand colors
        brand: createColorPalette('brand', color.brand),
        // Neutral colors
        neutral: createColorPalette('neutral', color.neutral),
        // Semantic colors (auto-resolved for light/dark)
        semantic: {
          light: {
            bg: {
              primary: resolveToken(tokens.semantic.light.bg.primary),
              secondary: resolveToken(tokens.semantic.light.bg.secondary),
              tertiary: resolveToken(tokens.semantic.light.bg.tertiary),
              inverse: resolveToken(tokens.semantic.light.bg.inverse),
            },
            text: {
              primary: resolveToken(tokens.semantic.light.text.primary),
              secondary: resolveToken(tokens.semantic.light.text.secondary),
              tertiary: resolveToken(tokens.semantic.light.text.tertiary),
              inverse: resolveToken(tokens.semantic.light.text.inverse),
              accent: resolveToken(tokens.semantic.light.text.accent),
              accentHover: resolveToken(tokens.semantic.light.text.accentHover),
            },
            border: {
              primary: resolveToken(tokens.semantic.light.border.primary),
              secondary: resolveToken(tokens.semantic.light.border.secondary),
              focus: resolveToken(tokens.semantic.light.border.focus),
              error: resolveToken(tokens.semantic.light.border.error),
            },
            accent: {
              primary: resolveToken(tokens.semantic.light.accent.primary),
              hover: resolveToken(tokens.semantic.light.accent.hover),
              active: resolveToken(tokens.semantic.light.accent.active),
              subtle: resolveToken(tokens.semantic.light.accent.subtle),
              subtleHover: resolveToken(tokens.semantic.light.accent.subtleHover),
            },
            success: {
              primary: resolveToken(tokens.semantic.light.success.primary),
              subtle: resolveToken(tokens.semantic.light.success.subtle),
            },
            warning: {
              primary: resolveToken(tokens.semantic.light.warning.primary),
              subtle: resolveToken(tokens.semantic.light.warning.subtle),
            },
            danger: {
              primary: resolveToken(tokens.semantic.light.danger.primary),
              subtle: resolveToken(tokens.semantic.light.danger.subtle),
            },
          },
          dark: {
            bg: {
              primary: resolveToken(tokens.semantic.dark.bg.primary),
              secondary: resolveToken(tokens.semantic.dark.bg.secondary),
              tertiary: resolveToken(tokens.semantic.dark.bg.tertiary),
              inverse: resolveToken(tokens.semantic.dark.bg.inverse),
            },
            text: {
              primary: resolveToken(tokens.semantic.dark.text.primary),
              secondary: resolveToken(tokens.semantic.dark.text.secondary),
              tertiary: resolveToken(tokens.semantic.dark.text.tertiary),
              inverse: resolveToken(tokens.semantic.dark.text.inverse),
              accent: resolveToken(tokens.semantic.dark.text.accent),
              accentHover: resolveToken(tokens.semantic.dark.text.accentHover),
            },
            border: {
              primary: resolveToken(tokens.semantic.dark.border.primary),
              secondary: resolveToken(tokens.semantic.dark.border.secondary),
              focus: resolveToken(tokens.semantic.dark.border.focus),
              error: resolveToken(tokens.semantic.dark.border.error),
            },
            accent: {
              primary: resolveToken(tokens.semantic.dark.accent.primary),
              hover: resolveToken(tokens.semantic.dark.accent.hover),
              active: resolveToken(tokens.semantic.dark.accent.active),
              subtle: resolveToken(tokens.semantic.dark.accent.subtle),
              subtleHover: resolveToken(tokens.semantic.dark.accent.subtleHover),
            },
            success: {
              primary: resolveToken(tokens.semantic.dark.success.primary),
              subtle: resolveToken(tokens.semantic.dark.success.subtle),
            },
            warning: {
              primary: resolveToken(tokens.semantic.dark.warning.primary),
              subtle: resolveToken(tokens.semantic.dark.warning.subtle),
            },
            danger: {
              primary: resolveToken(tokens.semantic.dark.danger.primary),
              subtle: resolveToken(tokens.semantic.dark.danger.subtle),
            },
          },
        },
        // Direct semantic aliases for easy use
        background: 'var(--semantic-bg-primary)',
        'background-secondary': 'var(--semantic-bg-secondary)',
        'background-tertiary': 'var(--semantic-bg-tertiary)',
        foreground: 'var(--semantic-text-primary)',
        'foreground-secondary': 'var(--semantic-text-secondary)',
        'foreground-tertiary': 'var(--semantic-text-tertiary)',
        border: 'var(--semantic-border-primary)',
        'border-secondary': 'var(--semantic-border-secondary)',
        accent: 'var(--semantic-accent-primary)',
        'accent-hover': 'var(--semantic-accent-hover)',
        'accent-subtle': 'var(--semantic-accent-subtle)',
        success: 'var(--semantic-success-primary)',
        'success-subtle': 'var(--semantic-success-subtle)',
        warning: 'var(--semantic-warning-primary)',
        'warning-subtle': 'var(--semantic-warning-subtle)',
        danger: 'var(--semantic-danger-primary)',
        'danger-subtle': 'var(--semantic-danger-subtle)',
        // shadcn/ui conventional color names
        muted: 'hsl(var(--color-muted-hsl) / <alpha-value>)',
        'muted-foreground': 'hsl(var(--color-muted-foreground-hsl) / <alpha-value>)',
        card: 'var(--semantic-bg-tertiary)',
        'card-foreground': 'var(--semantic-text-primary)',
        popover: 'var(--semantic-bg-tertiary)',
        'popover-foreground': 'var(--semantic-text-primary)',
        destructive: 'var(--semantic-danger-primary)',
        'destructive-foreground': 'var(--semantic-text-primary)',
        primary: 'var(--semantic-accent-primary)',
        'primary-foreground': 'var(--semantic-text-primary)',
        secondary: 'var(--semantic-bg-secondary)',
        'secondary-foreground': 'var(--semantic-text-primary)',
        'accent-foreground': 'var(--semantic-text-primary)',
        'border-border': 'var(--semantic-border-primary)',
        input: 'var(--color-input)',
        'ring-offset-background': 'var(--semantic-bg-primary)',
      },
      fontFamily: {
        sans: fontFamily.sans,
        mono: fontFamily.mono,
      },
      fontSize: Object.fromEntries(
        Object.entries(fontSize).map(([key, value]) => [
          key,
          Array.isArray(value) ? value : [value, { lineHeight: '1.5' }],
        ])
      ),
      fontWeight,
      letterSpacing,
      borderRadius,
      boxShadow: Object.fromEntries(
        Object.entries(boxShadow).map(([key, value]) => [key, resolveToken(value)])
      ),
      transitionDuration: {
        fast: '150ms',
        normal: '200ms',
        slow: '300ms',
      },
      transitionTimingFunction: {
        DEFAULT: 'cubic-bezier(0.4, 0, 0.2, 1)',
      },
      zIndex,
      screens: Object.fromEntries(
        Object.entries(breakpoint).map(([key, value]) => [key, value])
      ),
      container: {
        center: true,
        padding: '1rem',
        screens: Object.fromEntries(
          Object.entries(container).map(([key, value]) => [key, value])
        ),
      },
      spacing: Object.fromEntries(
        Object.entries(space).map(([key, value]) => [key, value])
      ),
      // Custom utilities for the dashboard
      animation: {
        'fade-in': 'fadeIn 200ms ease-out',
        'slide-up': 'slideUp 300ms cubic-bezier(0.16, 1, 0.3, 1)',
        'slide-down': 'slideDown 200ms ease-out',
        'scale-in': 'scaleIn 150ms ease-out',
        'pulse-soft': 'pulseSoft 2s ease-in-out infinite',
        'spin-slow': 'spin 3s linear infinite',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        slideDown: {
          '0%': { opacity: '0', transform: 'translateY(-8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        scaleIn: {
          '0%': { opacity: '0', transform: 'scale(0.95)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        pulseSoft: {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.6' },
        },
      },
    },
  },
  plugins: [],
};

export default config;