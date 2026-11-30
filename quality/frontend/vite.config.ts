import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// Quality only talks to its own backend; it never proxies to HerbLens.
const qualityBackend = process.env.QUALITY_BACKEND_ORIGIN || "http://127.0.0.1:8100";

export default defineConfig({
  plugins: [vue()],
  server: {
    host: "127.0.0.1",
    port: 5174,
    strictPort: true,
    proxy: {
      "/quality-api": {
        target: qualityBackend,
        changeOrigin: false,
      },
    },
  },
  test: {
    environment: "jsdom",
  },
});
