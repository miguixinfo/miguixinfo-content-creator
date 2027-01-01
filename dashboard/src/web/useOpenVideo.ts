// Which video is open. It is kept in the history of the browser, with the same address: its
// back button returns to the library, and a reload stays on the video.
import { useCallback, useEffect, useRef, useState } from 'react';

export interface Opened {
  project: string;
  video: string;
}

function inState(state: unknown): Opened | null {
  const video = (state as { video?: Partial<Opened> } | null)?.video;
  return typeof video?.project === 'string' && typeof video.video === 'string'
    ? { project: video.project, video: video.video }
    : null;
}

/**
 * The open video, and how to open and leave it. The focus returns to what opened it, or to
 * `fallback` if that is not there any more; `fallback` must be stable.
 */
export function useOpenVideo(fallback: () => void) {
  const [opened, setOpened] = useState(() => inState(window.history.state));
  const opener = useRef<HTMLElement | null>(null);
  const was = useRef(opened);

  useEffect(() => {
    const moved = () => setOpened(inState(window.history.state));
    window.addEventListener('popstate', moved);
    return () => window.removeEventListener('popstate', moved);
  }, []);

  useEffect(() => {
    if (was.current && !opened) {
      if (opener.current?.isConnected) opener.current.focus();
      else fallback();
    }
    was.current = opened;
  }, [opened, fallback]);

  const open = useCallback((video: Opened, from: HTMLElement) => {
    opener.current = from;
    window.history.pushState({ video }, '');
    setOpened(video);
  }, []);
  // The entry of the history that `open` made is still there after a reload.
  const close = useCallback((forget = false) => {
    // What opened it is about to go: the focus is not for it.
    if (forget) opener.current = null;
    if (inState(window.history.state)) window.history.back();
  }, []);

  return { opened, open, close };
}
