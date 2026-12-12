import { defineConfig } from 'vite';
// R6 has no local Word endpoint: both local and hosted sites are static.
export default defineConfig({ base: '/gost/' });
