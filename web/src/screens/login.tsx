import { useEffect, useRef } from "react";
import { Brand } from "../components/identity";
import { mountLogin } from "../workspace/login.js";
import { api } from "../workspace/client";
import "../styles/login.css";

export const route = { path: "/sign-in" };

export default function LoginScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => mountLogin(ref.current!, api).destroy, []);
  return (
    <div className="cx-login-page">
      <header className="cx-login-bar">
        <Brand />
      </header>
      <main className="cx-login-main">
        <div className="cx-login-card" ref={ref} />
      </main>
    </div>
  );
}
