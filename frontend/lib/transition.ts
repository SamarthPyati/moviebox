import { flushSync } from 'react-dom';

/** Apply a state change as a view transition: elements with a matching viewTransitionName glide, the rest crossfade. */
export function withTransition(update: () => void) {
  if (!document.startViewTransition || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return update();
  // `ready` rejects when a newer transition replaces this one. That is expected, not an error.
  document.startViewTransition(() => flushSync(update)).ready.catch(() => {});
}
