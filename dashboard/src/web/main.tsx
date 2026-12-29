import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App.js';
import { enter } from './session.js';

// Once, outside React: the link can only be used once.
const entering = enter({
  hash: window.location.hash,
  clearHash: () => window.history.replaceState(null, '', window.location.pathname),
  storage: window.sessionStorage,
  request: window.fetch.bind(window),
});

const root = document.getElementById('root');
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App entering={entering} />
    </StrictMode>,
  );
}
