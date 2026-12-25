import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// El dev server va en 3000 a proposito: los 3010/3011/3012 son las cajas de
// Grafana del bot y no hay que pisarlas.
export default defineConfig({
  plugins: [react()],
  server: { port: 3000, open: true },
  preview: { port: 3000 },
  base: "./",
});
