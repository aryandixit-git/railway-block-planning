import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";
// Vite dev server proxies /api -> FastAPI so the browser makes same-origin
// calls (no CORS surprises in dev). In prod, set VITE_API_BASE_URL instead.
export default defineConfig({
    plugins: [react()],
    resolve: {
        alias: { "@": path.resolve(__dirname, "./src") },
    },
    server: {
        port: 5173,
        proxy: {
            "/api": {
                target: process.env.VITE_PROXY_TARGET || "http://localhost:8000",
                changeOrigin: true,
                rewrite: function (p) { return p.replace(/^\/api/, ""); },
            },
        },
    },
});
