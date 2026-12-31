import { defineConfig, loadEnv, Plugin } from "vite";
import react from "@vitejs/plugin-react";

/** Puts the product name in the page title and in the file phones read when the app is added to the home screen. */
function brand(name: string): Plugin {
  const manifest = JSON.stringify({
    name, short_name: name, start_url: "/login?app", scope: "/", display: "standalone", background_color: "#f4f7fb", theme_color: "#245b78",
    icons: [192, 512].map((size) => ({ src: `/icon-${size}.png`, sizes: `${size}x${size}`, type: "image/png", purpose: "any maskable" })),
  });
  const safe = name.replace(/[&<>"]/g, (letter) => `&#${letter.charCodeAt(0)};`);
  return {
    name: "brand",
    transformIndexHtml: (html) => html.replaceAll("%APP_NAME%", safe),
    generateBundle() { this.emitFile({ type: "asset", fileName: "app.webmanifest", source: manifest }); },
    configureServer(server) {
      server.middlewares.use("/app.webmanifest", (_, reply) => { reply.setHeader("Content-Type", "application/manifest+json"); reply.end(manifest); });
    },
  };
}

export default defineConfig(({ mode }) => {
  const name = loadEnv(mode, "..", "APP_NAME").APP_NAME?.trim() || "SalonSphere";
  return {
    plugins: [react(), brand(name)],
    define: { __APP_NAME__: JSON.stringify(name) },
    // The backend only accepts requests from port 5173, so fail clearly if it is taken.
    server: { port: 5173, strictPort: true },
    // For test-on-phone.ps1: the pages and the API share one temporary https address.
    preview: { host: "127.0.0.1", port: 4173, strictPort: true, allowedHosts: [".trycloudflare.com"], proxy: { "/api": "http://127.0.0.1:8000" } },
  };
});
