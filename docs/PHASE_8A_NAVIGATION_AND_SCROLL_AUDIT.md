# Phase 8A — Navigation & Scroll Audit

Evidence from source: `frontend/src/App.jsx`, `frontend/src/style.css`, `frontend/src/components/ui.jsx`, `tests/browser/workflows.cjs` (Phase 7A run: 144 PASS at 1440px + 390px; no tablet viewport case exists).

## 1. Current behavior (confirmed from code)

| Area | Current implementation | Effect |
|---|---|---|
| Routing | `useState('overview')` page state (App.jsx:99); **no router dependency**, no URL/hash updates, no `popstate` handling | Back/Forward do nothing useful; refresh always lands on Overview; pages cannot be linked/shared; browser history is single-entry |
| Page change | `setPage(id)` only (sidebar App.jsx:195; strip :276-278; footers :297-298) | **Scroll position is preserved** (window scrolls the `.main` flow) — navigating from the bottom of a long page lands mid-page on the next; focus stays on the clicked button |
| Page mount | `PageTransition`+`Page` keyed by `${page}-${business.id}` (App.jsx:281-282) | Previous page unmounts → all local form state destroyed; business switch also resets every form |
| Scroll containers | Window scrolls `.main`; sidebar is `position:sticky; height:100dvh; overflow-y:auto` (style.css:76-79) — nested scroll by design | Acceptable pattern, but on short viewports the sidebar footer (status/logout) is below the fold inside its own scroll area; no fade/shadow affordance signals more content |
| Mobile nav | ≤820px: sidebar becomes fixed drawer (`display:none` → `.open` flex, style.css:424-441) + scrim; workflow-steps `flex-wrap` (App.jsx strip) | Drawer pattern itself is sound; the 9-button strip wraps into a tall block that dominates the mobile viewport top |
| Sticky headers | Sidebar sticky only; topbar is **not** sticky | On long pages (Documents 555 lines, Industrial, Passport) the business selector + module title scroll away; users lose context |
| Validation focus | Errors raise a global banner (`ErrorNote`, App.jsx:271); `Field` has static `hint` only (ui.jsx:34-42) | Error may be off-screen above the fold; invalid field never receives focus; no `aria-invalid`/`aria-describedby` wiring |
| Active state | Sidebar `.active` + `aria-current="page"` (App.jsx:192-193); strip uses `aria-current="step"` | Correct *within* the state model — but with no URL, screen-reader/bookmark state cannot reflect it |
| Skip link | Exists (`#main-content`, tabindex -1, style.css:454) | Good, but programmatic navigation never moves focus to it |

## 2. Desired behavior (specification for 8B)

1. **Clicking a module opens the correct page *and URL*** (`#/documents` hash routing preferred — zero server config, works from the single-origin Docker serving; History API is the alternative).
2. **Main content starts at the correct scroll position:** forward navigation → scroll-to-top + focus to the page `<h2>`/main region; Back/Forward → restore the previous scroll position per URL (browser-native with hash routing + `scrollRestoration`, or manual sessionStorage map).
3. **Active item always visible:** sidebar auto-scrolls the active item into view when the rail itself is scrolled; collapsed rail shows tooltips (exists) — keep.
4. **Form state preserved:** per-business, per-page drafts in `sessionStorage` (keyed `draft:{businessId}:{page}`), restored on return, cleared on successful submit. Business switch must not silently destroy the other business's drafts.
5. **Validation brings the user to the field:** inline `aria-invalid` + hint-as-error on `Field`; error summary links (or auto-focus) to the first invalid control.
6. **Next-step navigation is meaningful:** Next-action card targets the *supplying* module for the top missing input (see journey doc §3); remove linear Previous/Continue.
7. **Back/Forward predictable:** URL-per-module + scroll restoration (above); AuthGate deep-link returns to the intended module after login.
8. **Mobile:** drawer pattern retained; workflow strip replaced by the checklist/next-action card (no 9-button wrap block); topbar business selector stays reachable (consider sticky mini-bar on mobile only).

## 3. Proposed implementation notes (frontend only, unless noted)

| Change | Where | Risk |
|---|---|---|
| Hash router (`#/<page>`, default `#/overview`), `hashchange` listener driving `setPage` | `App.jsx` | Low — pages already keyed by id; lazy imports unchanged |
| Scroll management: `window.scrollTo(0,0)` + `mainRef.focus()` on forward nav; per-hash scroll map for popstate | `App.jsx` | Low |
| Draft persistence hook (`useDraft(key)`) wrapping Documents/Passport/Recommendations/Optimizer forms | `components/ui.jsx` + pages | Medium — must scope by business and clear on confirm/save |
| Inline validation: extend `Field` with `error` prop → `aria-invalid`, `aria-describedby`, error-styled hint; forms map API field errors to fields; focus first invalid | `ui.jsx`, pages | Medium — API error shapes vary (`detail.errors[]` already parsed in api.js:11-13) |
| Sticky topbar (desktop) with business selector | `style.css` | Low |
| Sidebar active-item `scrollIntoView({block:'nearest'})` on page change | `App.jsx` | Low |

No backend change is required for routing/scroll/drafts. The dependency-explanation fields (`missing[]`, `next_action`) are the one additive backend change (journey doc §6).

## 4. Confirmed defects vs recommendations

**Confirmed defects:** no URLs/Back-Forward (1), no scroll reset/focus (2), form-state loss (4), global-only validation (5), strip wrap block on mobile (8, minor).
**Recommendations:** sticky topbar, sidebar auto-scroll, draft persistence scope, error-summary pattern.

## 5. 8B test additions

- Playwright: direct-load `#/documents` (deep link), Back/Forward across three modules, refresh mid-page, scroll Restoration assertions, draft survive-navigate assertions, validation-error focus assertion. Viewports: 1440 / **768 (new)** / 390.
