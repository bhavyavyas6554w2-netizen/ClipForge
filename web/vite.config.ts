import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    sourcemap: false,
    rolldownOptions: {
      output: {
        manualChunks: (moduleId: string) => {
          const norm = moduleId.replace(/\\/g, '/');
          if (!norm.includes('/node_modules/')) {
            return null;
          }
          if (norm.includes('/framer-motion/') || norm.includes('/motion-')) {
            return 'vendor-motion';
          }
          if (norm.includes('/lucide-react/')) {
            return 'vendor-icons';
          }
          if (norm.includes('/recharts/') || norm.includes('/d3-')) {
            return 'vendor-charts';
          }
          if (norm.includes('/react/') || norm.includes('/react-dom/') || norm.includes('/scheduler/')) {
            return 'vendor-react';
          }
          return 'vendor-misc';
        },
      },
    },
  },
});
