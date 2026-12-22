# Transitions

Reusable motion recipes, with the versions used in MovieBox. They are plain CSS and browser APIs, with
no animation library, so they copy into any project. The JavaScript helper assumes React.

## Rules

1. **Motion answers an action.** Something moves because the person did something, and it shows what changed.
   No fade-in on scroll, no hover animation on every card.
2. **One big idea per product.** In MovieBox it is the room changing colour. Everything else stays small.
3. **Three speeds are enough.** Set them once and never write a duration inline.
4. **Never block input.** The page must stay clickable while things move.
5. **Reduced motion is part of the feature.** Everything must still work, instantly, with motion off.

```css
:root {
  --quick: 180ms;  /* feedback: presses, small panels */
  --move: 380ms;   /* things changing place */
  --room: 700ms;   /* the whole page changing */
  --settle: cubic-bezier(0.2, 0.8, 0.2, 1);  /* fast start, soft landing */
}

@media (prefers-reduced-motion: reduce) {
  *, *::before { transition: none !important; animation: none !important; }
}
```

## Choosing one

| When | Use | In MovieBox |
| --- | --- | --- |
| The context or theme changes | 1. Room change | Picking a mood, opening a film, light or dark theme |
| A list is reordered, filtered or replaced | 2. Glide and swap | "Surprise me", moods, filters |
| A small panel or extra control appears | 3. Unfold | Search results, rating stars |
| A button is hovered, pressed or switched on | 4. Buttons | Every button |
| An item is dismissed but can be undone | 5. Dim | Skipping a film |
| A choice is being made for the person | 6. Marquee reveal | "Surprise me" |

## 1. Room change

The page's colours are CSS variables chosen by one attribute for the context and one for the theme.
Registering them as colours lets the browser fade the variables themselves, so text, borders and
gradients mixed from them all change together from a single transition.

```css
@property --ground { syntax: '<color>'; inherits: true; initial-value: #15231f; }
@property --ink    { syntax: '<color>'; inherits: true; initial-value: #d3ddd2; }

[data-mood='any']     { --night: #15231f; --night-ink: #d3ddd2; --day: #d5dfd6; --day-ink: #1b2c26; }
[data-mood='intense'] { --night: #2a1412; --night-ink: #e9cfc8; --day: #e5d0ca; --day-ink: #3b1511; }

body {
  --ground: var(--night); --ink: var(--night-ink);
  background: var(--ground);
  color: var(--ink);
  transition: --ground var(--room) ease, --ink var(--room) ease;
}
[data-theme='light'] body { --ground: var(--day); --ink: var(--day-ink); }
```

```ts
document.body.dataset.mood = 'intense';
document.documentElement.dataset.theme = 'light';
```

- For colours that are easy on the eyes: keep saturation low, tint every neutral, and avoid pure black and
  pure white. Aim for 10:1 to 12:1 between ink and ground; the maximum of 21:1 is glaring in the dark.
- Check contrast in both themes (4.5:1 for body text, 3:1 for large text).
- Set the theme in a small inline script in `<head>`. Otherwise a saved theme flashes the wrong colours on load.
- Browsers without `@property` change colour instantly.
- Files: `frontend/app/globals.css`, `frontend/lib/mood.ts`, `frontend/components/ThemeToggle.tsx`

## 2. Glide and swap

Items in both the old and new list glide to their new place. The rest crossfade. The browser does the
measuring through the View Transitions API.

```ts
import { flushSync } from 'react-dom';

export function withTransition(update: () => void) {
  if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) return update();
  document.startViewTransition(() => flushSync(update)).ready.catch(() => {});
}
```

```tsx
<article style={{ viewTransitionName: `film-${film.id}` }}>...</article>

withTransition(() => setFilms(next));
```

```css
::view-transition { pointer-events: none; }
::view-transition-group(*) { animation-duration: var(--move); animation-timing-function: var(--settle); }
```

- Each name must be unique on the page. A duplicate cancels the whole transition.
- Fetch first, then start the transition. The page is frozen while the update function runs.
- `flushSync` is needed because React otherwise updates after the browser has taken its "after" picture.
- `.ready.catch` hides the expected rejection when a second click interrupts the first.
- Browsers without the API just update instantly.
- Files: `frontend/lib/transition.ts`, `frontend/app/page.tsx`

## 3. Unfold

A panel opens downwards from the control that caused it. `@starting-style` gives a newly added element
something to transition from, so no JavaScript is needed.

```css
.unfold { clip-path: inset(0 -4px -4px -4px); transition: clip-path var(--quick) var(--settle); }
@starting-style { .unfold { clip-path: inset(0 -4px 100% -4px); } }
```

- `clip-path` does not affect layout, so nothing around it jumps.
- The `-4px` leaves room for outlines and focus rings, which would otherwise be cut off.
- It animates opening only. Closing is instant, which suits search and menus.
- Files: `frontend/components/Search.tsx`, `frontend/components/LibraryActions.tsx`

## 4. Buttons

Four small signals, each with its own meaning: hover fills, press sinks, on stays filled, and a tick
draws itself when something is saved.

```css
.btn {
  box-shadow: inset 0 0 0 2px var(--ink);
  background: linear-gradient(var(--ink), var(--ink)) no-repeat left / 0% 100%;
  transition: background-size var(--move) var(--settle), color var(--quick), scale var(--quick) var(--settle);
}
@media (hover: hover) { .btn:hover { background-size: 100% 100%; color: var(--ground); } }
.btn:active { scale: 0.96; }

/* Text button: the same idea as an underline */
.act { background: linear-gradient(currentColor, currentColor) no-repeat left bottom / 0% 2px; transition: background-size var(--move) var(--settle); }
.act:hover { background-size: 100% 2px; }

/* Tick that draws itself when it is added to the page */
.tick path { stroke-dasharray: 20; stroke-dashoffset: 0; transition: stroke-dashoffset var(--move) var(--settle); }
@starting-style { .tick path { stroke-dashoffset: 20; } }
```

- Keep hover inside `@media (hover: hover)`. On touch screens it otherwise sticks after a tap.
- Do not fade a button while a fast request runs. It reads as a flicker.
- Files: `frontend/app/globals.css`, `frontend/components/LibraryActions.tsx`

## 5. Dim

```tsx
<div className={`transition-opacity ${skipped ? 'opacity-30' : ''}`}>...</div>
```

- The item stays where it is, so a mistaken click is easy to undo. Remove it on the next refresh instead.
- Dim the picture, not the text or the undo button, so both stay readable.
- Files: `frontend/components/MovieCard.tsx`, `frontend/components/LeadFilm.tsx`

## 6. Marquee reveal

Ten seconds of posters drift past, fading at both edges, and slow to a stop with the chosen one centred.
The others fade away, then the strip gives way to the result. All the timing is CSS; JavaScript only
listens for the end.

```css
.marquee { container-type: inline-size; animation: marquee-fade 10s linear both; }
.marquee-view { overflow: hidden; mask-image: linear-gradient(to right, transparent, black 18%, black 82%, transparent); }
.marquee-strip { display: flex; width: max-content; gap: var(--gap); animation: marquee-drift 8.4s cubic-bezier(0.25, 0.35, 0.35, 1) both; }
.marquee-strip > :not([data-chosen]) { animation: marquee-others 10s linear both; }

@keyframes marquee-fade { 0%, 100% { opacity: 0; } 6%, 93% { opacity: 1; } }
@keyframes marquee-others { 0%, 80% { opacity: 1; } 90%, 100% { opacity: 0.08; } }
/* --after: how many items follow the chosen one */
@keyframes marquee-drift {
  to { transform: translateX(calc(50cqw + var(--poster) / 2 + var(--after) * (var(--poster) + var(--gap)) - 100%)); }
}
```

```tsx
<div className="marquee" onAnimationEnd={(e) => { if (e.target === e.currentTarget) onDone(); }}>
```

- Anything that moves for more than five seconds needs a pause control (WCAG 2.2.2). Also hold it on hover and
  keyboard focus, and offer a way to skip it.
- Pause with `animation-play-state` on the wrapper and everything inside, so the parts stay in step.
- Lay it over the result it reveals, so the page does not jump when it ends.
- Animation events bubble. Check `target`, or the first inner animation to finish will end it early.
- About a dozen items in ten seconds is readable. Many more becomes a blur.
- Skip it entirely for reduced motion and show the result.

### Handing it over

Arrows at each edge let people take control. The drift is a transform, but browsing works best as real scrolling
(swipes, keyboard focus and snapping come free), so the first press swaps one for the other without a jump:

```ts
const drift = -new DOMMatrix(getComputedStyle(strip).transform).m41;   // where the animation is now
from.current = drift + (view.clientWidth - poster) / 2;                // plus the padding added when handed over
// after rendering with the animation off and overflow-x: auto
view.scrollLeft = from.current;
view.scrollTo({ left: target * pitch, behavior: 'smooth' });
```

- Make the whole edge the button, not only the arrow.
- Turn on `scroll-snap-type` only after the first scroll settles, or the browser snaps at once and it jumps.
- Count quick presses from the target, not from what is centred, or presses during the glide are lost.
- Once someone has taken over, never end it for them. Give them a button to leave.
- Prefer arrows to dots above about seven items: dots become too small to tap and say nothing about what they show.
- Files: `frontend/components/Marquee.tsx`, `frontend/app/globals.css`

## Checklist for a new project

- [ ] Copy the variables and the reduced-motion block first.
- [ ] Pick one big transition that says something about the subject, then add 3 and 4.
- [ ] Click quickly and repeatedly: nothing should queue up, flash or log an error.
- [ ] Turn on reduced motion in the system settings and try everything again.
