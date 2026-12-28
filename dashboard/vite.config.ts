import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  root: 'src/web',
  plugins: [react()],
  build: {
    outDir: '../../dist/web',
    emptyOutDir: true,
    // No `data:` addresses: the page policy only allows files of the panel.
    assetsInlineLimit: 0,
  },
});
