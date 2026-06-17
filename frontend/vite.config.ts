import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The Python dashboard server (run_dashboard.py) owns the /state API and, in
// production, serves this app's built `dist/`. In dev, Vite serves the app with
// HMR and proxies /state to that Python server so the data is identical.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/state": "http://127.0.0.1:8787",
      "/strategies": "http://127.0.0.1:8787",
    },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
