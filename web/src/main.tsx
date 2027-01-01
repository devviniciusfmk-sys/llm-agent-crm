import { StrictMode } from "react";
import type { ComponentType } from "react";
import { createRoot } from "react-dom/client";
import { Notice, Shell, type ShellSection } from "./components";
import "./styles/base.css";

// Every file in ./screens is one route, so blocks add screens without editing this file.
interface Screen {
  route: { path: string; current?: ShellSection };
  default: ComponentType;
}
function requestPath() {
  const path = location.pathname.replace(/\/index\.html$/, "").replace(/\/+$/, "") || "/";
  // The static /crm/ page is the same app, not a separate tour.
  return path === "/crm" ? "/" : path;
}

const screens = Object.values(import.meta.glob<Screen>("./screens/*.tsx", { eager: true }));
const path = requestPath();
const screen = screens.find((s) => s.route.path === path);

const sectionByPath: Partial<Record<string, ShellSection>> = { "/painel": "home", "/ficha": "board" };

function App() {
  if (screen?.route.path === "/entrar") return <screen.default />;
  const current = screen?.route.current ?? sectionByPath[path];
  return (
    <Shell current={current}>
      {screen ? <screen.default /> : <Notice tone="warn">Page not found.</Notice>}
    </Shell>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
