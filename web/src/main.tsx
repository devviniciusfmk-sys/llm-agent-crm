import { StrictMode } from "react";
import type { ComponentType } from "react";
import { createRoot } from "react-dom/client";
import { Notice, Shell } from "./components";
import "./styles/base.css";

// Every file in ./screens is one route, so blocks add screens without editing this file.
interface Screen {
  route: { path: string; current?: "board" | "chats" | "approvals" };
  default: ComponentType;
}
const screens = Object.values(import.meta.glob<Screen>("./screens/*.tsx", { eager: true }));
const screen = screens.find((s) => s.route.path === location.pathname);
// A new path also goes into SCREEN_PATHS in app/main.py, or the server answers 404.
const extra = [
  { href: "/painel", label: "Painel" },
  { href: "/ficha", label: "Ficha" },
  { href: "/entrar", label: "Entrar" },
].map(({ href, label }) => (
  <a key={href} href={href} aria-current={location.pathname === href ? "page" : undefined}>
    {label}
  </a>
));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Shell current={screen?.route.current} extra={extra}>
      {screen ? <screen.default /> : <Notice tone="warn">Página não encontrada.</Notice>}
    </Shell>
  </StrictMode>,
);
