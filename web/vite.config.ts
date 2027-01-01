import { readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = "http://127.0.0.1:8000";

export default defineConfig({
  base: "./",
  plugins: [react(), {
    name: "ambern-site-navigation",
    transformIndexHtml: {
      order: "post",
      handler(html) {
        if (!html.includes("<!-- ambern-site-nav -->")) return html;
        const nav = readFileSync(new URL("./crm/site-nav.html", import.meta.url), "utf8");
        return html.replace("<!-- ambern-site-nav -->", nav).replace("</head>", [
          '<link rel="stylesheet" href="ambern-bar/font.css">',
          '<script type="module" src="ambern-bar/bar.js"></script>',
          "</head>",
        ].join("\n"));
      },
    },
  }],
  server: { proxy: { "/api": api, "/simulator": api } },
  build: {
    rollupOptions: {
      input: {
        app: "index.html",
        crm: "crm/index.html",
      },
    },
  },
});
