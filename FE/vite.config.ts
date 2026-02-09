import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";
import path from "path";

// Plugin to handle SPA routing - serves index.html for all routes
const spaFallback = () => {
  return {
    name: "spa-fallback",
    configureServer(server) {
      return () => {
        server.middlewares.use((req, res, next) => {
          // Skip API calls and static assets
          if (
            req.url?.startsWith("/api") ||
            req.url?.startsWith("/src") ||
            req.url?.startsWith("/@") ||
            req.url?.includes(".")
          ) {
            return next();
          }
          // For all other routes, serve index.html for SPA routing
          if (req.url && !req.url.startsWith("/index.html")) {
            req.url = "/index.html";
          }
          next();
        });
      };
    },
    configurePreviewServer(server) {
      return () => {
        server.middlewares.use((req, res, next) => {
          // Skip static assets
          if (
            req.url?.startsWith("/api") ||
            req.url?.startsWith("/src") ||
            req.url?.includes(".")
          ) {
            return next();
          }
          // For all other routes, serve index.html for SPA routing
          if (req.url && !req.url.startsWith("/index.html")) {
            req.url = "/index.html";
          }
          next();
        });
      };
    },
  };
};

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => ({
  server: {
    host: "::",
    port: 8080,
  },
  plugins: [react(), spaFallback()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  preview: {
    port: 8080,
  },
}));
