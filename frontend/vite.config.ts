import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

const backendOrigin = process.env.VITE_BACKEND_ORIGIN || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [vue()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": {
        target: backendOrigin,
        changeOrigin: false,
      },
      "/health": {
        target: backendOrigin,
        changeOrigin: true,
      },
      "/admin": {
        target: backendOrigin,
        changeOrigin: true,
      },
      "/static": {
        target: backendOrigin,
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
  },
});
