import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Pinned, and strict so a clash fails loudly instead of drifting. Another
  // project on this machine owns 5173 and falls back through 5174, so letting
  // the panel pick its own port put the two on the same one — a stale tab from
  // the other project then requested its /@fs/ URLs from ours. 5175 is already
  // in the backend's CORS allow-list (see backend/api/.env.example).
  server: {
    port: 5175,
    strictPort: true,
  },
})
