import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => ({
  envDir: mode !== "test" && !process.env.VITE_SUPABASE_URL ? ".." : undefined,
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: "supabase", test: /node_modules[/\\]@supabase/ },
            { name: "react", test: /node_modules[/\\](react|react-dom)/ },
          ],
        },
      },
    },
  },
  server: {
    proxy: {
      "/api": process.env.VITE_BACKEND_URL ?? "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "jsdom",
    coverage: {
      include: ["src/**"],
      exclude: ["src/main.tsx"],
      thresholds: { statements: 80 },
    },
  },
}));
