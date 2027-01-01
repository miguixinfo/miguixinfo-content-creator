import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { createApi, createListen } from './api.js';
import './app.css';
import { App } from './App.js';
import { enter } from './session.js';

const request = window.fetch.bind(window);
// Once, outside React: the link can only be used once.
const entering = enter({
  hash: window.location.hash,
  clearHash: () => window.history.replaceState(null, '', window.location.pathname),
  storage: window.sessionStorage,
  request,
});
const api = createApi(request, window.sessionStorage);
const listen = createListen(request, window.sessionStorage);

const root = document.getElementById('root');
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App entering={entering} api={api} listen={listen} />
    </StrictMode>,
  );
}
