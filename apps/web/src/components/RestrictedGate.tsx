"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useMe } from "@/components/Shell";
import { api } from "@/lib/api";

export function RestrictedGate({ children }: { children: ReactNode }) {
  const me = useMe();
  return <GateBody key={me.tenant.id}>{children}</GateBody>;
}

function GateBody({ children }: { children: ReactNode }) {
  const me = useMe();
  const [password, setPassword] = useState("");
  const [expiresAt, setExpiresAt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const unlocked = expiresAt > Date.now();
  useEffect(() => {
    if (!expiresAt) return;
    const timer = window.setTimeout(() => {
      setExpiresAt(0);
      void api("/v1/auth/restricted/lock", { method: "POST" }).catch(() => undefined);
    }, Math.max(0, expiresAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [expiresAt]);

  async function unlock() {
    setBusy(true);
    setError("");
    try {
      const grant = await api<{ expires_in: number }>("/v1/auth/restricted/unlock", {
        method: "POST", body: JSON.stringify({ password }),
      });
      setExpiresAt(Date.now() + Math.min(300, grant.expires_in) * 1000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Acesso não liberado.");
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  if (me.tenant.role !== "owner") return <div className="alert bad">Área exclusiva do proprietário.</div>;
  if (!unlocked) return <section className="card">
    <h1>Área restrita</h1>
    <p>Confirme sua senha adicional para acessar configurações de integração e recebimento.</p>
    <form onSubmit={(e) => { e.preventDefault(); void unlock(); }}>
      <label>Senha adicional<input type="password" autoComplete="off" value={password}
        onChange={(e) => setPassword(e.target.value)} /></label>
      <button className="primary" disabled={busy || !password}>Desbloquear</button>
    </form>
    {error && <p role="alert">{error}</p>}
  </section>;
  return <>
    <div className="row">
      <p className="muted">Acesso protegido temporário — máximo de cinco minutos.</p>
      <button onClick={() => {
        setExpiresAt(0);
        void api("/v1/auth/restricted/lock", { method: "POST" }).catch(() => undefined);
      }}>Bloquear área</button>
    </div>
    {children}
  </>;
}
