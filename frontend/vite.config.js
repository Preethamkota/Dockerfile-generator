import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// API server used by the dev server proxy.
const backend = process.env.DFGEN_API_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": backend,
      "/health": backend,
      "/docs": backend,
      "/openapi.json": backend,
    },
  },
  test: {
    environment: "node",
  },
});
