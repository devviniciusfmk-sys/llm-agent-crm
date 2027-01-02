import { siteDemo } from "./lib/runtime";
import { StrictMode, useEffect, useState } from "react";
import type { ComponentType } from "react";
import { createRoot } from "react-dom/client";
import { Notice, Shell, type ShellSection } from "./components";
import { navigate, normalizeLocation, routePath } from "./nav.js";
import "./styles/base.css";

// Every file in ./screens is one route, so blocks add screens without editing this file.
interface Screen {
  route: { path: string; current?: ShellSection };
  default: ComponentType;
}
const screens = Object.values(import.meta.glob<Screen>("./screens/*.tsx", { eager: true }));

const sectionByPath: Partial<Record<string, ShellSection>> = { "/home": "home", "/deal": "board" };

function here() {
  return location.pathname + location.search;
}

function App() {
  const [place, setPlace] = useState(here);
  useEffect(() => {
    const sync = () => { normalizeLocation(); setPlace(here()); };
    function onClick(event: MouseEvent) {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const link = (event.target as Element | null)?.closest?.("a");
      if (!link || link.target || link.hasAttribute("download")) return;
      const href = link.getAttribute("href");
      if (!href || href.startsWith("#")) return;
      if (navigate(href)) event.preventDefault();
    }
    window.addEventListener("popstate", sync);
    document.addEventListener("click", onClick);
    return () => {
      window.removeEventListener("popstate", sync);
      document.removeEventListener("click", onClick);
    };
  }, []);
  const requested = routePath();
  const path = requested === "/" ? (siteDemo ? "/pipeline" : "/home") : requested;
  const screen = screens.find((s) => s.route.path === path);
  if (screen?.route.path === "/sign-in") return <screen.default key={place} />;
  const current = screen?.route.current ?? sectionByPath[path];
  return (
    <Shell current={current} extra={siteDemo && <a className="crm-next" href="/revision-impact/">Next project →</a>}>
      {screen ? <screen.default key={place} /> : <Notice tone="warn">Page not found.</Notice>}
    </Shell>
  );
}

normalizeLocation();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
