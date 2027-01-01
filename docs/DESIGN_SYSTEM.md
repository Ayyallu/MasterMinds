# MasterMinds design system (US-50)

Every screen is built from shared tokens and components. New pages should not
introduce raw colours, spacing or one-off controls.

## Tokens (`frontend/app/globals.css`, `:root`)
- **Colour:** semantic tokens first: `--bg-app`, `--bg-surface`, `--bg-subtle`, `--bg-muted`, `--border`, `--border-strong`, `--text-strong`, `--text`, `--text-muted`, `--text-faint`, `--accent`, `--focus-ring`, and the status sets `--success-*`, `--warning-*`, `--danger-*`, `--info-*`. Brand fills: `--fill-brand`, `--fill-brand-hover`, `--fill-brand-soft` (flat colours).
- **Type:** `--font-sans`, `--font-display`, `--font-mono`; sizes `--text-xs` to `--text-4xl`. Font files live in `frontend/app/fonts/` (Inter, Plus Jakarta Sans); do not use `next/font/google`, which downloads at build time.
- **Spacing:** `--s-1` (4px) to `--s-16` (64px).
- **Radius:** `--r-xs` to `--r-xl`, `--r-full`.
- **Elevation and motion:** `--shadow-xs` to `--shadow-lg`, `--shadow-focus`; `--ease`, `--dur-fast`, `--dur`. `prefers-reduced-motion` turns animations off.

## Look (2027-01-01)
- **Direction:** calm, exact, the order of an exam hall. Neutral surfaces, one flat indigo, and real product screens instead of decoration.
- **Signature:** the filled answer bubble. It is the logo (`components/BrandMark.tsx`), the mark of the current page in the sidebar and the state of an exam (`badge-dot`). Do not use it as decoration elsewhere.
- No gradients between hues, glows, colour washes, gradient text or coloured shadows. Background, surfaces, borders and text are neutral greys in both themes.
- **Floating bars** (sidebar, top bars, exam header and bottom bar) use `--bg-glass`; cards, tables, forms and dialogs are solid. Never put one bar inside another.
- Weights 400 to 600. Labels, table headers and group titles are in sentence case. Short texts end without a full stop.
- A page title names the page, not the person. States are a bubble and a word; `Badge` without `dot` is a small tag for a value.
- Figures sit in one strip (`.dash-tiles`, `.grid-stats`); a zero is quieter. Links to other pages are rows (`.link-row`), buttons are for actions.
- Small facts about a thing (type, marks, version) are one line of text (`.meta`), not a row of coloured tags. Nothing stands above a page title.
- Options of a question are letters in bubbles (`.answer-list`); the filled one is the answer.
- **Buttons:** indigo is the main step; ink (`success`) is a step that is final for somebody else, such as approving or submitting; the solid red one is only in the dialog that asks. In lists, deleting is red text. More than three actions in a row go into `MoreMenu`.
- No long dashes in texts, and plural blocks instead of "(s)".
- Urdu: no letter spacing (`globals.css` turns it off for `dir="rtl"`) and more line height in large titles.
- `components/ExamPreview.tsx` is a still of the exam screen on the landing and account pages. Change it when the real screen (`ExamScreen.tsx`) changes.
- Entrance animations use `backwards` fill and end at `transform: none`. A transform left on a page section traps `position: fixed`, which used to cut dialogs off.

## Themes
- Light is the default. `:root[data-theme="dark"]` redefines the tokens only; component CSS does not change.
- `lib/theme.ts` holds the choice per device (`localStorage` `mm_theme`: light, dark, or absent for "follow the device"). A small script in `app/layout.tsx` sets `data-theme` before first paint, so there is no flash.
- The header picker is `components/ThemeToggle.tsx` (staff and student shells). The exam screen follows the saved choice.
- Text tokens are chosen for at least 4.5:1 contrast on `--bg-surface` and `--bg-app` in both themes. Brand colours used as text (`--brand-600/700`, `--indigo-600`, `--accent`) switch to light indigo in dark mode.

## Components (`frontend/components/ui.tsx`)
Button, Card/CardHeader, Field/Input/Select/Textarea, Table, Tabs, Dialog/ConfirmDialog (drawn in `body`, so a table or bar never cuts one off), MoreMenu, Toast (`useToast`), Badge/StatusBadge, Alert, EmptyState, ErrorState, LoadingState/Spinner, PageHeader, Stat, AsyncView/useAsync. `QuestionCard` takes its buttons as `footer`. Shells: `AppShell` (staff), `StudentShell` (students), `AuthLayout` (sign-in and account pages).

## College branding
The college logo and name appear in the header of both shells (`InstitutionChip`). On phones the type/code line, the product name, the user name and the Sign out label are hidden so the logo and name still fit. The sign-in page shows the college card (US-48).

## Accessibility (WCAG 2.1 AA)
- Every input has a visible label or `aria-label`; icon-only buttons have `aria-label`.
- Browser tests run axe-core (pinned dev dependency) through `frontend/e2e/a11y.py` and fail on any serious or critical WCAG 2.1 A/AA issue, colour contrast included. They wait for entrance animations to finish first, since measuring mid-fade gives false failures.
- Covered: sign-in (search and college card), student dashboard, exam screen, faculty dashboard, each in light and dark (`frontend/e2e/test_accessibility.py`). A planted low-contrast element proves the check fails when it should.
- axe does not catch everything (it skipped a low-contrast focused button on the exam screen that was found by eye), so check new screens in both themes visually as well.

## Mobile app
- `mobile/lib/core/theme.dart` holds the same colours as a Material theme; screens take colours and text styles from it, never raw values.
- Standard Material parts with solid white (dark: near black) cards, a hairline border and 16 px corners; no glass, no tinted dialogs. The system's own font.
- Shared parts in `mobile/lib/core/widgets.dart`: `BrandMark`, `StatusPill` (bubble and word, filled while it is live), `AnswerBubble`, `LinkCard` (pages to go to), `IconLine`, `Notice`. One filled button per card; `inkButton` for submitting an exam.
- The same mark is drawn in `BrandMark`, the launcher icons, `ic_reminder.xml` and the start screens (`ic_brand.xml`, `LaunchImage`). Change them together.
- Check new screens in light, dark, Urdu and with the largest text on a 360 dp phone.
