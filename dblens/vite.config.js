import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";

const proxy = (port) =>
  Object.fromEntries(
    ["/api", "/auth", "/health"].map((path) => [
      path,
      { target: "http://127.0.0.1:" + port, changeOrigin: false },
    ]),
  );
export default defineConfig(({ mode }) => ({
  server: { proxy: proxy(8090), strictPort: true },
  preview: {
    proxy: proxy(mode === "e2e" ? 18090 : 8090),
    port: 5173,
    strictPort: true,
  },
  plugins: [
    vue(),
    {
      name: "offline-shell",
      apply: "build",
      enforce: "post",
      generateBundle(_, bundle) {
        const files = [
          "/",
          "/manifest.webmanifest",
          "/mark.svg",
          "/192.png",
          "/512.png",
          ...Object.keys(bundle)
            .filter((f) => f.startsWith("assets/"))
            .map((f) => "/" + f),
        ];
        const worker = readFileSync("worker.js", "utf8").replace(
          "__FILES__",
          JSON.stringify(files),
        );
        this.emitFile({
          type: "asset",
          fileName: "sw.js",
          source: worker.replace(
            "__VERSION__",
            createHash("sha256").update(worker).digest("hex").slice(0, 16),
          ),
        });
      },
    },
  ],
}));
