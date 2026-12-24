# MasterMinds design system (US-50)

Every screen is built from shared tokens and components. New pages should not
introduce raw colours, spacing or one-off controls.

## Tokens (`frontend/app/globals.css`, `:root`)
- **Colour:** semantic tokens first: `--bg-app`, `--bg-surface`, `--bg-subtle`, `--bg-muted`, `--border`, `--border-strong`, `--text-strong`, `--text`, `--text-muted`, `--text-faint`, `--accent`, `--focus-ring`, and the status sets `--success-*`, `--warning-*`, `--danger-*`, `--info-*`. Brand gradients: `--grad-brand`, `--grad-brand-soft`.
- **Type:** `--font-sans`, `--font-display`, `--font-mono`; sizes `--text-xs` to `--text-4xl`. Font files live in `frontend/app/fonts/` (Inter, Plus Jakarta Sans); do not use `next/font/google`, which downloads at build time.
- **Spacing:** `--s-1` (4px) to `--s-16` (64px).
- **Radius:** `--r-xs` to `--r-xl`, `--r-full`.
- **Elevation and motion:** `--shadow-xs` to `--shadow-lg`, `--shadow-focus`; `--ease`, `--dur-fast`, `--dur`. `prefers-reduced-motion` turns animations off.

## Themes
- Light is the default. `:root[data-theme="dark"]` redefines the tokens only; component CSS does not change.
- `lib/theme.ts` holds the choice per device (`localStorage` `mm_theme`: light, dark, or absent for "follow the device"). A small script in `app/layout.tsx` sets `data-theme` before first paint, so there is no flash.
- The header picker is `components/ThemeToggle.tsx` (staff and student shells). The exam screen follows the saved choice.
- Text tokens are chosen for at least 4.5:1 contrast on `--bg-surface` and `--bg-app` in both themes. Brand colours used as text (`--brand-600/700`, `--indigo-600`, `--accent`) switch to light indigo in dark mode.

## Components (`frontend/components/ui.tsx`)
Button, Card/CardHeader, Field/Input/Select/Textarea, Table, Tabs, Dialog/ConfirmDialog, Toast (`useToast`), Badge/StatusBadge, Alert, EmptyState, ErrorState, LoadingState/Spinner, PageHeader, Stat, AsyncView/useAsync. Shells: `AppShell` (staff), `StudentShell` (students), `AuthLayout` (sign-in and account pages).

## College branding
The college logo and name appear in the header of both shells (`InstitutionChip`). On phones the type/code line, the product name, the user name and the Sign out label are hidden so the logo and name still fit. The sign-in page shows the college card (US-48).

## Accessibility (WCAG 2.1 AA)
- Every input has a visible label or `aria-label`; icon-only buttons have `aria-label`.
- Browser tests run axe-core (pinned dev dependency) through `frontend/e2e/a11y.py` and fail on any serious or critical WCAG 2.1 A/AA issue, colour contrast included. They wait for entrance animations to finish first, since measuring mid-fade gives false failures.
- Covered: sign-in (search and college card), student dashboard, exam screen, faculty dashboard, each in light and dark (`frontend/e2e/test_accessibility.py`). A planted low-contrast element proves the check fails when it should.
- axe does not catch everything (it skipped a low-contrast focused button on the exam screen that was found by eye), so check new screens in both themes visually as well.
