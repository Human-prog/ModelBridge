import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import tailwindcss from 'tailwindcss';
import autoprefixer from 'autoprefixer';

export default defineConfig({
  plugins: [react()],
  css: {
    postcss: {
      plugins: [
        tailwindcss(),
        autoprefixer(),
        // Fix invalid media queries rejected by lightningcss (vite 8.x)
        {
          postcssPlugin: 'fix-invalid-media-query',
          AtRule: {
            media: (atRule) => {
              if (atRule.params.includes('min-width: 100%')) {
                atRule.params = atRule.params.replace('min-width: 100%', 'min-width: 100vw');
              }
            },
          },
        },
      ],
    },
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 8767,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8765',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: '../src/modelbridge/dashboard/dist',
    emptyOutDir: true,
  },
});