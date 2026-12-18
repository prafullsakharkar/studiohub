import type React from 'react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';

/** Remembered in this browser only, like the other display choices. */
const KEPT = 'studiohub.assistantWidth';
const USUAL = 440;
const NARROWEST = 340;
const KEY_STEP = 24;

const read = (): number => {
  try {
    return Number(localStorage.getItem(KEPT)) || USUAL;
  } catch {
    return USUAL;
  }
};
const keep = (width: number) => {
  try {
    localStorage.setItem(KEPT, String(width));
  } catch {
    /* a private window or blocked storage: the width lasts until the page closes */
  }
};
const halfOfScreen = () => Math.floor(window.innerWidth / 2);

/**
 * The panel's left edge: drag it, or use the arrow keys, for a width between 340 px and half of the screen. The width
 * is the body's `--assistant-width`, which the panel and the boxes that float beside it read, so that dragging draws
 * none of the conversation again. A phone has no room for this: there the panel fills the screen.
 */
export const ResizeHandle: React.FC = () => {
  const [chosen, setChosen] = useState(read);
  const [widest, setWidest] = useState(halfOfScreen);
  const drag = useRef<{ x: number; width: number } | null>(null);
  const within = (width: number) => Math.min(widest, Math.max(NARROWEST, Math.round(width)));
  // A choice made in a larger window is kept for when it is large again.
  const width = within(chosen);

  useEffect(() => {
    const measure = () => setWidest(halfOfScreen());
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, []);
  useLayoutEffect(() => {
    document.body.style.setProperty('--assistant-width', `${width}px`);
  }, [width]);
  useEffect(
    () => () => {
      document.body.style.removeProperty('--assistant-width');
    },
    [],
  );

  const drop = () => {
    if (drag.current) keep(width);
    drag.current = null;
  };
  return (
    // biome-ignore lint/a11y/useSemanticElements: an <hr> cannot be dragged or hold the focus ring of a splitter
    <div
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label="Resize the assistant"
      aria-valuemin={Math.min(NARROWEST, widest)}
      aria-valuemax={widest}
      aria-valuenow={width}
      title="Drag to resize"
      className="max-sm:hidden absolute inset-y-0 -left-1 z-10 w-2 cursor-col-resize touch-none select-none transition-colors hover:bg-cyan-500/40 active:bg-cyan-500/60 focus-visible:bg-cyan-500/60 focus:outline-none"
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        // No text of the page is selected on the way.
        event.preventDefault();
        event.currentTarget.setPointerCapture?.(event.pointerId);
        drag.current = { x: event.clientX, width };
      }}
      onPointerMove={(event) => {
        if (drag.current) setChosen(within(drag.current.width + drag.current.x - event.clientX));
      }}
      onPointerUp={drop}
      onPointerCancel={drop}
      onKeyDown={(event) => {
        const next = { ArrowLeft: width + KEY_STEP, ArrowRight: width - KEY_STEP, Home: NARROWEST, End: widest }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        setChosen(within(next));
        keep(within(next));
      }}
    />
  );
};
