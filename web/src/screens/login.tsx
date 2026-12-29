import { useEffect, useRef } from "react";
import { mountLogin } from "../d3/login.js";
import { api } from "../d3/client";
import "../d3/d3.css";

export const route = { path: "/entrar" };

export default function LoginScreen() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => mountLogin(ref.current!, api).destroy, []);
  return <div ref={ref} />;
}
