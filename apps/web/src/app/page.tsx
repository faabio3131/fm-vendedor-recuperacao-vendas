"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Shell, useMe } from "@/components/Shell";
import { api, brl, type MyPlan, type Onboarding, type RecoverySummary } from "@/lib/api";

function Overview() {
  const me = useMe();
  const [recovery, setRecovery] = useState<RecoverySummary | null>(null);
  const [onboarding, setOnboarding] = useState<Onboarding | null>(null);
  const [assignedPlan, setAssignedPlan] = useState<MyPlan | null>(null);

  useEffect(() => {
    api<RecoverySummary>("/v1/recovery/summary").then(setRecovery).catch(() => setRecovery(null));
    api<Onboarding>("/v1/onboarding").then(setOnboarding).catch(() => setOnboarding(null));
    api<MyPlan>("/v1/plan").then(setAssignedPlan).catch(() => setAssignedPlan(null));
  }, []);

  const planName = assignedPlan?.plan?.name ?? (me.plan.key ? `Plano ${me.plan.key}` : "Sem plano");

  return (
    <>
      <h1>Visão geral</h1>
      <p className="muted">Seu plano e o estado das conexões.</p>

      {onboarding && onboarding.done < onboarding.total && (
        <div className="card" aria-label="Progresso dos primeiros passos">
          <strong>
            Primeiros passos: {onboarding.done} de {onboarding.total}
          </strong>
          <div
            className="progress"
            role="progressbar"
            aria-label="Progresso geral"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={onboarding.percent}
          >
            <span style={{ width: `${onboarding.percent}%` }} />
          </div>
          <div className="muted">
            Próximo: {onboarding.steps.find((s) => !s.done)?.title}.{" "}
            <Link href="/onboarding">Ver o que falta</Link>
          </div>
        </div>
      )}

      <div className="grid">
        <div className="card">
          <div className="muted">Plano</div>
          <strong>{planName}</strong>
          <div className="muted">{me.plan.status === "active" ? "Ativo" : me.plan.status}</div>
        </div>
        {recovery && (
          <div className="card">
            <div className="muted">Recuperado (30 dias)</div>
            <strong>{brl(recovery.recovered_cents)}</strong>
            <div className="muted">
              <Link href="/recovery">{recovery.cases_by_status.recovered} vendas recuperadas</Link>
            </div>
          </div>
        )}
        <div className="card">
          <div className="muted">Conexões</div>
          <strong>Configurações protegidas</strong>
          <div className="muted">Acesso exclusivo do proprietário</div>
        </div>
      </div>

      {me.tenant.role === "owner" && (
        <div className="card"><Link href="/connections">Área restrita</Link></div>
      )}
    </>
  );
}

export default function Page() {
  return (
    <Shell>
      <Overview />
    </Shell>
  );
}
