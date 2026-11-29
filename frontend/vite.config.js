import { defineConfig } from 'vite';
export default defineConfig({ cacheDir: process.env.VITE_CACHE_DIR || 'node_modules/.vite' });
