import { useEffect, useState } from 'react';

import { PANEL_NAME } from '../shared/api.js';

/** The empty page of this step: the library comes next. */
export function App({ entering }: { entering: Promise<boolean> }) {
  const [inside, setInside] = useState<boolean | null>(null);
  useEffect(() => {
    void entering.then(setInside);
  }, [entering]);
  return (
    <main>
      <h1>{PANEL_NAME}</h1>
      {inside === false && <p role="alert">No hay sesión. Arranca el panel otra vez.</p>}
    </main>
  );
}
