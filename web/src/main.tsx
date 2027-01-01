import { StrictMode } from "react";
import type { ComponentType } from "react";
import { createRoot } from "react-dom/client";
import { Notice, Shell, useLanguage, type ShellSection } from "./components";
import { text } from "./lib/i18n.js";
import "./styles/base.css";

// Every file in ./screens is one route, so blocks add screens without editing this file.
interface Screen {
  route: { path: string; current?: ShellSection };
  default: ComponentType;
}
const screens = Object.values(import.meta.glob<Screen>("./screens/*.tsx", { eager: true }));
const screen = screens.find((s) => s.route.path === location.pathname);

function App() {
  useLanguage();
  if (screen?.route.path === "/entrar") return <screen.default />;
  const current = screen?.route.current ?? ({ "/painel": "home", "/ficha": "board" } as const)[
    screen?.route.path as "/painel" | "/ficha"
  ];
  return (
    <Shell current={current}>
      {screen ? <screen.default /> : <Notice tone="warn">{text("Página não encontrada.", "Page not found.")}</Notice>}
    </Shell>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
