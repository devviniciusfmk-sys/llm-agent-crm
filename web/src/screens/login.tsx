import { useEffect, useRef } from "react";
import { Brand, LanguageSwitch } from "../components/identity";
import { mountLogin } from "../d3/login.js";
import { api } from "../d3/client";
import "../styles/login.css";

export const route = { path: "/entrar" };

export default function LoginScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => mountLogin(ref.current!, api).destroy, []);
  return (
    <div className="cx-login-page">
      <header className="cx-login-bar">
        <Brand />
        <LanguageSwitch />
      </header>
      <main className="cx-login-main">
        <div className="cx-login-card" ref={ref} />
      </main>
    </div>
  );
}
