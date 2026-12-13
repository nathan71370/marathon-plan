// Sheets and dialogs can stack (a dialog over a sheet). Escape closes only
// the one on top.
const stack: Array<() => void> = [];
let listening = false;

function onKeydown(e: KeyboardEvent) {
  if (e.key !== "Escape" || stack.length === 0) return;
  e.preventDefault();
  stack[stack.length - 1]();
}

/** Registers an open overlay; returns the function that unregisters it. */
export function registerOverlay(close: () => void): () => void {
  stack.push(close);
  if (!listening && typeof window !== "undefined") {
    window.addEventListener("keydown", onKeydown);
    listening = true;
  }
  return () => {
    const i = stack.lastIndexOf(close);
    if (i !== -1) stack.splice(i, 1);
  };
}

/** Svelte action: registers the overlay while the node is mounted and moves focus into it. */
export function overlay(node: HTMLElement, close: () => void) {
  const previous = document.activeElement as HTMLElement | null;
  const unregister = registerOverlay(close);
  node.focus({ preventScroll: true });
  return {
    destroy() {
      unregister();
      if (previous?.isConnected) previous.focus({ preventScroll: true });
    },
  };
}
