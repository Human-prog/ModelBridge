# ModelBridge Figma Redesign Plan

## Current Dashboard Analysis

**Current State**: Single embedded HTML file (~1386 lines) with:
- Embedded CSS (custom properties, dark theme, green accent)
- Vanilla JS (route handling, API calls, state management)
- Sections: Overview, Models, Providers, Platforms, Compatibility, Profiles, Credentials, TOTP, Settings, Audit, Resources
- Loopback-only binding (127.0.0.1:8766)
- No authentication on dashboard itself
- Mobile-responsive but desktop-first

**Pain Points**:
- Monolithic file hard to maintain
- No component library / design system
- Hard to test UI in isolation
- No TypeScript, no build step
- Limited accessibility (ARIA, keyboard nav)
- No theming support beyond CSS vars
- Dashboard + API coupled in same process

## Redesign Scope

### Phase 1: Design System & Spec (Week 1)
- [ ] **Design tokens** - Colors, spacing, typography, shadows, radii, motion
- [ ] **Component library spec** - Button, Card, Table, Form, Modal, Toast, Tabs, Navigation, Charts
- [ ] **Icon system** - Lucide/Phosphor or custom SVG set
- [ ] **Accessibility baseline** - WCAG 2.1 AA, focus management, ARIA patterns
- [ ] **Responsive breakpoints** - Mobile (375), Tablet (768), Desktop (1280), Wide (1536)
- [ ] **Dark/Light theme** - CSS-in-JS tokens for both

### Phase 2: Figma Mockups (Week 1-2)

#### Core Dashboard Pages
| Page | Priority | Key Components |
|------|----------|----------------|
| **Overview / Home** | P0 | Metrics cards, activity chart, quick actions, status strip |
| **Models** | P0 | Data table, filter/sort, model cards, add/edit modal |
| **Providers** | P0 | Provider cards, health status, config forms, test connection |
| **Platforms** | P0 | Platform grid, compatibility matrix, install flow |
| **Marketplace** | P0 | Plugin catalog, search/filter, purchase flow, license manager |
| **Billing** | P0 | Tier comparison, subscription management, usage meters, invoice history |
| **Settings** | P1 | Tabs: General, Security (mTLS/OIDC/WA), API Keys, Team, Integrations |
| **Audit Logs** | P1 | Filterable table, export, real-time tail, severity badges |
| **Resources** | P1 | System metrics (CPU, RAM, GPU, disk), charts, alerts |
| **Profiles** | P1 | Profile cards, switcher, import/export, validation |
| **Credentials** | P2 | Vault view, TOTP, rotate, test, backup/restore |

#### Marketing / Public Pages (if in scope)
- Landing page with hero, features, pricing, testimonials, footer
- Documentation site (separate or integrated)
- Onboarding flow (first-run wizard)

### Phase 3: Component Library Build (Week 2-3)
- React + TypeScript + Vite
- Tailwind CSS (design tokens) or CSS Modules + CSS Variables
- Storybook for component documentation
- Unit tests (Vitest + Testing Library)
- Visual regression (Chromatic or Playwright)

### Phase 4: Dashboard Migration (Week 3-4)
- New React dashboard on separate port (8767)
- Proxy API calls to existing FastAPI (8765)
- Feature parity with current dashboard
- Gradual rollout with feature flags
- Deprecate embedded HTML

## Figma File Structure

```
ModelBridge Design System
├── 01 Foundations
│   ├── Colors (Primitive + Semantic)
│   ├── Typography
│   ├── Spacing & Sizing
│   ├── Shadows & Elevation
│   ├── Border Radius
│   ├── Motion & Easing
│   ├── Breakpoints
│   └── Z-Index Scale
├── 02 Components
│   ├── Atoms
│   │   ├── Button (Primary, Secondary, Outline, Ghost, Destructive)
│   │   ├── Input, Select, Textarea, Checkbox, Radio, Switch
│   │   ├── Badge, Tag, Avatar, Icon, Tooltip, Popover
│   │   ├── Spinner, Skeleton, Divider
│   ├── Molecules
│   │   ├── Card (Metric, Data, Action, Plugin, Provider)
│   │   ├── Table (Sortable, Filterable, Selectable, Expandable)
│   │   ├── Form Field, Search, Filter Bar, Pagination
│   │   ├── Modal, Drawer, Toast, Confirmation Dialog
│   │   ├── Tabs, Segmented Control, Breadcrumb
│   │   ├── Chart (Line, Bar, Donut, Sparkline)
│   │   ├── Status Indicator, Progress, Stepper
│   ├── Organisms
│   │   ├── Navigation (Sidebar, Topbar, Breadcrumbs)
│   │   ├── Data Table Toolbar, Plugin Card, Provider Card
│   │   ├── Billing Tier Card, Usage Meter, Invoice Row
│   │   ├── Marketplace Grid, Purchase Modal, License Panel
│   │   ├── Settings Panel, Profile Switcher, Credential Vault
├── 03 Templates
│   ├── Dashboard Layout (Sidebar + Content)
│   ├── Settings Layout (Tabs + Panels)
│   ├── Modal Layouts
│   ├── Empty States
│   ├── Error States
│   ├── Loading States
├── 04 Pages (Dashboard)
│   ├── Overview
│   ├── Models
│   ├── Providers
│   ├── Platforms
│   ├── Marketplace
│   ├── Billing
│   ├── Settings (6 tabs)
│   ├── Audit Logs
│   ├── Resources
│   ├── Profiles
│   ├── Credentials
├── 05 Pages (Marketing) [Optional]
│   ├── Landing
│   ├── Pricing
│   ├── Docs Home
│   ├── Onboarding
└── 06 Prototypes & Flows
    ├── First-run Onboarding
    ├── Plugin Purchase Flow
    ├── Subscription Upgrade
    ├── Provider Setup Wizard
    └── mTLS/OIDC Config
```

## Design Token Spec (Starting Point)

### Colors (OKLCH for perceptual uniformity)
```css
/* Primitive - Brand */
--color-brand-50: oklch(0.95 0.05 145);
--color-brand-100: oklch(0.90 0.08 145);
--color-brand-500: oklch(0.55 0.15 145);  /* Primary accent */
--color-brand-600: oklch(0.48 0.16 145);
--color-brand-700: oklch(0.40 0.14 145);

/* Primitive - Neutral */
--color-neutral-0: oklch(1 0 0);
--color-neutral-50: oklch(0.98 0 0);
--color-neutral-100: oklch(0.96 0 0);
--color-neutral-900: oklch(0.15 0 0);
--color-neutral-950: oklch(0.08 0 0);

/* Semantic - Light */
--color-bg-primary: var(--color-neutral-50);
--color-bg-secondary: var(--color-neutral-100);
--color-bg-tertiary: var(--color-neutral-0);
--color-text-primary: var(--color-neutral-950);
--color-text-secondary: var(--color-neutral-600);
--color-border: var(--color-neutral-200);
--color-accent: var(--color-brand-600);
--color-accent-hover: var(--color-brand-700);
--color-success: oklch(0.55 0.15 150);
--color-warning: oklch(0.70 0.15 85);
--color-danger: oklch(0.55 0.20 25);

/* Semantic - Dark (current dashboard theme) */
@media (prefers-color-scheme: dark) {
  --color-bg-primary: var(--color-neutral-950);
  --color-bg-secondary: var(--color-neutral-900);
  --color-bg-tertiary: var(--color-neutral-800);
  --color-text-primary: var(--color-neutral-50);
  --color-text-secondary: var(--color-neutral-400);
  --color-border: var(--color-neutral-700);
  --color-accent: var(--color-brand-500);
  --color-accent-hover: var(--color-brand-400);
}
```

### Spacing Scale (4px base)
```css
--space-0: 0;
--space-1: 4px;   /* 0.25rem */
--space-2: 8px;   /* 0.5rem */
--space-3: 12px;  /* 0.75rem */
--space-4: 16px;  /* 1rem */
--space-5: 20px;  /* 1.25rem */
--space-6: 24px;  /* 1.5rem */
--space-8: 32px;  /* 2rem */
--space-10: 40px; /* 2.5rem */
--space-12: 48px; /* 3rem */
--space-16: 64px; /* 4rem */
```

### Typography
```css
--font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
--font-mono: 'JetBrains Mono', 'Fira Code', ui-monospace, monospace;

--text-xs: 0.75rem;    /* 12px */
--text-sm: 0.875rem;   /* 14px */
--text-base: 1rem;     /* 16px */
--text-lg: 1.125rem;   /* 18px */
--text-xl: 1.25rem;    /* 20px */
--text-2xl: 1.5rem;    /* 24px */
--text-3xl: 1.875rem;  /* 30px */
--text-4xl: 2.25rem;   /* 36px */

--font-normal: 400;
--font-medium: 500;
--font-semibold: 600;
--font-bold: 700;
```

### Border Radius
```css
--radius-none: 0;
--radius-sm: 4px;
--radius-md: 8px;
--radius-lg: 12px;
--radius-xl: 16px;
--radius-2xl: 24px;
--radius-full: 9999px;
```

### Shadows
```css
--shadow-xs: 0 1px 2px rgba(0,0,0,0.05);
--shadow-sm: 0 1px 3px rgba(0,0,0,0.1), 0 1px 2px rgba(0,0,0,0.06);
--shadow-md: 0 4px 6px rgba(0,0,0,0.1), 0 2px 4px rgba(0,0,0,0.06);
--shadow-lg: 0 10px 15px rgba(0,0,0,0.1), 0 4px 6px rgba(0,0,0,0.05);
--shadow-xl: 0 20px 25px rgba(0,0,0,0.15), 0 10px 10px rgba(0,0,0,0.04);
```

## Technical Stack for New Dashboard

| Layer | Technology | Rationale |
|-------|------------|-----------|
| Framework | React 18 + TypeScript | Type safety, ecosystem, team familiarity |
| Build | Vite 5 | Fast HMR, optimized builds |
| Styling | Tailwind CSS v3.4 + CSS Variables | Design tokens, dark mode, responsive |
| State | TanStack Query + Zustand | Server state + client state separation |
| Routing | TanStack Router | Type-safe routing, loaders |
| Forms | React Hook Form + Zod | Validation, performance |
| Charts | Recharts or Tremor | Accessible, responsive charts |
| Icons | Lucide React | Consistent, tree-shakeable |
| Testing | Vitest + Testing Library + Playwright | Unit + integration + e2e |
| Storybook | Storybook 8 | Component documentation |
| Linting | Biome | Fast, unified formatter+linter |

## Migration Strategy

1. **Parallel run** - New dashboard on :8767, old on :8766
2. **API compatibility** - Same FastAPI endpoints, add `/api/v2` for new features
3. **Feature flags** - Roll out page by page
4. **User migration** - Redirect with opt-in banner
5. **Deprecation** - Remove embedded HTML after 2 releases

## Deliverables for This Phase

1. ✅ `MONETIZATION_STRATEGY.md` - Pricing, tiers, roadmap
2. 📋 `FIGMA_REDESIGN_PLAN.md` - This document
3. 🎨 Figma file with design system + page mockups
4. 📦 Component library (React + TypeScript + Storybook)
5. 🚀 New dashboard prototype on :8767

## Next Actions

1. **Review monetization strategy** - Confirm pricing/tier structure
2. **Confirm Figma scope** - Dashboard only or + marketing?
3. **Create Figma file** - Set up design system foundations
4. **Build component library** - Start with atoms (Button, Input, Card)
5. **Prototype key flows** - Plugin purchase, subscription upgrade, provider setup