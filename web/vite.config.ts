import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// En desarrollo, Vite reenvía la API a uvicorn (puerto 8080).
export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      "/v1": "http://localhost:8080",
      "/salud": "http://localhost:8080",
      "/api": "http://localhost:8000",
      "/auth": "http://localhost:8000",
    },
  },
});
