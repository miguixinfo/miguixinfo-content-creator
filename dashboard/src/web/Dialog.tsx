// A question that waits for an answer, with the band of the account it is about. The browser
// keeps the focus inside, closes it with Escape and gives the focus back.
import { useEffect, useRef, type ReactNode } from 'react';

import { together, type Project } from './projects.js';

export function Dialog({
  label,
  project,
  close,
  children,
}: {
  label: string;
  project: Project;
  /** Escape; it must do nothing while an order is on its way. */
  close: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const before = document.activeElement;
    dialog.current?.showModal();
    // It goes away with its element, not with `close`, which would be told as an answer.
    return () => {
      if (before instanceof HTMLElement && before.isConnected) before.focus();
      // Its button may be gone or stopped: then, to the title of the video.
      if (document.activeElement === document.body) {
        document.querySelector<HTMLElement>('.vid h1')?.focus();
      }
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      className={`dlg ${project.tone}`}
      aria-label={label}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      // A second Escape closes it without asking: it is left closed and its owner is told.
      onClose={close}
    >
      <div className="band">
        {project.letter && (
          <span className="mono" aria-hidden="true">
            {project.letter}
          </span>
        )}
        <div className="donde">
          <strong>{project.name}</strong>
          <span>{together(project.handles)}</span>
        </div>
      </div>
      {children}
    </dialog>
  );
}
