// Package the built demo for a static host at /crm/. Usage: node web/prepare-replay.mjs DEST
import { cp, mkdir, readFile, stat, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join, resolve } from "node:path";

if (process.argv.length !== 3) throw new Error("Expected a new destination directory");
const out = resolve(process.argv[2]);
const dist = fileURLToPath(new URL("./dist/", import.meta.url));
const built = await readFile(join(dist, "crm/index.html"), "utf8");
if (!built.includes("data-crm-demo") || !built.includes("<ambern-nav>") || built.includes("/src/main.tsx")) {
  throw new Error("Expected the built Ambern CRM demo in web/dist/crm");
}
// Vite's relative base puts the shared output one directory above the nested entry.
const index = built.replace(/(src|href)="\.\.\//g, '$1="./');
const assets = ["assets", "fonts", "ambern.svg", "crm/ambern-bar"];
for (const path of assets) await stat(join(dist, path));
await mkdir(out);
for (const path of assets) {
  await cp(join(dist, path), join(out, path.split("/").at(-1)), { recursive: true });
}
for (const route of ["", "pipeline", "home", "conversations", "agent", "deal", "sign-in",
  "painel", "conversas", "aprovacoes", "ficha", "entrar"]) {
  const dir = join(out, route);
  if (route) await mkdir(dir);
  await writeFile(join(dir, "index.html"), index, { flag: "wx" });
}
console.log("Ambern CRM demo prepared for /crm/.");
