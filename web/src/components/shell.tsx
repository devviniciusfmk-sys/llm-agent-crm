import { crmHref } from "../nav.js";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { shellApi, type ShellApi } from "../lib/shell-data";
import type { User } from "../lib/types";
import { Avatar, Brand, Icon } from "./identity";

const sections = {
  home: { path: "/painel", icon: "m3 10 9-7 9 7v10h-6v-6H9v6H3Z" },
  board: { path: "/pipeline", icon: "M3 4h18v16H3zM9 4v16m6-16v16" },
  chats: { path: "/conversas", icon: "M4.5 16.5 3 21l5.1-1.6a9 9 0 1 0-3.6-2.9ZM8 9h8m-8 4h5" },
  approvals: { path: "/aprovacoes", icon: "m10 4 2.2 6.1L18 12l-5.8 2L10 20l-2.1-6L2 12l5.9-1.9ZM19 2l.9 2.6L22 5.5l-2.1.8L19 9l-.9-2.7-2.1-.8 2.1-.9Z" },
} as const;

export type ShellSection = keyof typeof sections;
type ShellLinks = Record<ShellSection | "login", string>;
const defaultLinks: ShellLinks = {
  home: sections.home.path, board: sections.board.path, chats: sections.chats.path,
  approvals: sections.approvals.path, login: "/entrar",
};

function useSidebarData(api: ShellApi) {
  const [user, setUser] = useState<User | null>(null);
  const [counts, setCounts] = useState<{ chats?: number; approvals?: number }>({});
  useEffect(() => {
    let active = true;
    let revision = 0;
    let unsubscribe: (() => void) | undefined;
    setUser(null);
    setCounts({});
    async function refresh() {
      const request = ++revision;
      const [chats, approvals] = await Promise.allSettled([
        api.listConversations(), api.listProposals("pending"),
      ]);
      if (!active || revision !== request) return;
      setCounts({
        chats: chats.status === "fulfilled" ? chats.value.filter((c) => c.last_message?.direction === "in").length : undefined,
        approvals: approvals.status === "fulfilled" ? approvals.value.length : undefined,
      });
    }
    api.session().then(({ user }) => {
      if (!active || !user) return;
      setUser(user);
      void refresh();
      unsubscribe = api.subscribe(refresh);
    }).catch(() => {});
    return () => { active = false; unsubscribe?.(); };
  }, [api]);
  return { user, counts };
}

function Workspace() {
  return (
    <label className="cx-workspace">
      <span className="cx-workspace-icon">
        <Icon d="M3 16h18M6 20h12M7 13a5 5 0 0 1 10 0M12 3v2M4 7l2 1.5M20 7l-2 1.5" />
      </span>
      <span className="cx-workspace-copy">
        <span aria-hidden="true">Example Solar</span>
        <small>Example workspace</small>
      </span>
      <Icon d="m9 9 3-3 3 3m-6 6 3 3 3-3" size={14} />
      <select aria-label="Select workspace" defaultValue="example-solar">
        <option value="example-solar">Example Solar</option>
      </select>
    </label>
  );
}

export function Shell({ current, extra, children, api = shellApi, links = defaultLinks }: {
  current?: ShellSection; extra?: ReactNode; children: ReactNode; api?: ShellApi; links?: ShellLinks;
}) {
  const { user, counts } = useSidebarData(api);
  const [open, setOpen] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const settings = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function dismiss(e: PointerEvent | FocusEvent) {
      const target = e.target as Node;
      if (!settings.current?.contains(target) && !toggle.current?.contains(target)) setOpen(false);
    }
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape") { setOpen(false); toggle.current?.focus(); }
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const labels = {
    home: "Home", board: "Pipeline",
    chats: "Conversations", approvals: "Agent",
  };
  const accountLabel = user ? user.name : "Sign in";
  return (
    <div className="cx-shell">
      <a className="cx-skip" href="#crm-content">Skip to content</a>
      <header className="cx-rail-head">
        <a href={crmHref(links.home)}><Brand /></a>
        <button className="cx-mobile-settings" ref={toggle} type="button" aria-expanded={open}
          aria-controls="crm-settings" aria-label="Workspace menu" onClick={() => setOpen(!open)}>
          {user ? <Avatar name={user.name} /> : <Icon d="M4 6h16M4 12h16M4 18h16" />}
          <Icon d="m7 10 5 5 5-5" size={14} />
        </button>
      </header>
      <div className="cx-settings" id="crm-settings" ref={settings} data-open={open}>
        <Workspace />
        <footer className="cx-sidefoot">
          {extra}
          <a className="cx-account-link" href={crmHref(links.login)}>
            {user && <Avatar name={user.name} />}
            <span>{accountLabel}
              {user && <small>{user.role === "manager" ? "Manager" : "Seller"}</small>}
            </span>
            <Icon d="m9 6 6 6-6 6" size={14} />
          </a>
          <small className="cx-data-note">
            <Icon d="M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 11v5m0-9v.5" size={14} />
            Fictional data
          </small>
        </footer>
      </div>
      <nav className="cx-nav" aria-label="Main navigation">
        {(Object.keys(sections) as ShellSection[]).map((id) => {
          const count = id === "chats" || id === "approvals" ? counts[id] : undefined;
          const detail = id === "chats" ? "awaiting a reply" : "pending";
          return (
            <a key={id} href={crmHref(links[id])} data-section={id} aria-current={current === id ? "page" : undefined}
              aria-label={count == null ? undefined : `${labels[id]}, ${count} ${detail}`}>
              <Icon d={sections[id].icon} />
              <span>{labels[id]}</span>
              {count != null && <span className="cx-count" data-attention={id === "approvals" && count > 0}>{count}</span>}
            </a>
          );
        })}
      </nav>
      <main className="cx-main" id="crm-content" tabIndex={-1}>{children}</main>
    </div>
  );
}
