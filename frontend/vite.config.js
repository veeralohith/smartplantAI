import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
// The API runs on :8000 in dev; Vite proxies /api to it so the browser only
// ever talks to the frontend origin (no CORS / localhost issues in previews).
export default defineConfig({
    plugins: [react()],
    server: {
        host: '0.0.0.0',
        port: 5173,
        // The preview environment uses a per-session hostname; accept any host.
        allowedHosts: true,
        proxy: {
            '/api': {
                target: process.env.VITE_API_TARGET || 'http://localhost:8000',
                changeOrigin: true,
            },
        },
    },
});
