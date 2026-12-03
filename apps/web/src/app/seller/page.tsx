"use client";

import { useCallback, useEffect, useState } from "react";
import { KnowledgeCard } from "@/components/KnowledgeCard";
import { MenuImporter } from "@/components/MenuImporter";
import { OfferPhotoGallery } from "@/components/OfferPhotoGallery";
import { HandoffReportCard, SandboxCard } from "@/components/SellerTools";
import { Shell, useMe } from "@/components/Shell";
import { api, brl, type AiUsage, type Offer, type SellerSettings } from "@/lib/api";

type Draft = { name: string; brand: string; category: string; description: string; price: string; payment_url: string };
const EMPTY: Draft = { name: "", brand: "", category: "", description: "", price: "", payment_url: "https://" };

function toCents(price: string): number {
  return Math.round(Number(price.replace(/\./g, "").replace(",", ".")) * 100);
}

function Seller() {
  const me = useMe();
  const canEdit = me.tenant.role === "owner" || me.tenant.role === "admin";
  const [offers, setOffers] = useState<Offer[]>([]);
  const [settings, setSettings] = useState<SellerSettings | null>(null);
  const [usage, setUsage] = useState<AiUsage | null>(null);
  const [persona, setPersona] = useState("");
  const [pauseMinutes, setPauseMinutes] = useState(15);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [note, setNote] = useState<{ kind: "ok" | "bad"; text: string } | null>(null);
  const [savingSettings, setSavingSettings] = useState(false);
  const [settingsFeedback, setSettingsFeedback] = useState<{ kind: "ok" | "bad"; text: string } | null>(null);
  const validPause = Number.isInteger(pauseMinutes) && pauseMinutes >= 1 && pauseMinutes <= 240;
  const settingsChanged = settings !== null && (persona.trim() !== settings.ai_persona || pauseMinutes !== (settings.manual_pause_minutes ?? 15));

  const load = useCallback(() => {
    api<Offer[]>("/v1/seller/offers").then(setOffers).catch(() => undefined);
    api<AiUsage>("/v1/seller/usage").then(setUsage).catch(() => undefined);
    api<SellerSettings>("/v1/seller/settings")
      .then((s) => {
        setSettings(s);
        setPersona(s.ai_persona);
        setPauseMinutes(s.manual_pause_minutes ?? 15);
      })
      .catch(() => undefined);
  }, []);
  useEffect(load, [load]);

  const run = async (action: () => Promise<string>) => {
    try {
      setNote({ kind: "ok", text: await action() });
      load();
    } catch (e) {
      setNote({ kind: "bad", text: e instanceof Error ? e.message : "Erro." });
    }
  };

  const saveSettings = async (ai_enabled: boolean) => {
    if (!settings || savingSettings || !validPause) return;
    setSavingSettings(true);
    setSettingsFeedback(null);
    try {
      const updated = await api<SellerSettings>("/v1/seller/settings", {
        method: "PUT",
        body: JSON.stringify({ ai_enabled, ai_persona: persona, manual_pause_minutes: pauseMinutes }),
      });
      setSettings(updated);
      setPersona(updated.ai_persona);
      setPauseMinutes(updated.manual_pause_minutes ?? 15);
      setNote(null);
      setSettingsFeedback({ kind: "ok", text: "Ajustes salvos com sucesso." });
    } catch (e) {
      setSettingsFeedback({ kind: "bad", text: e instanceof Error ? e.message : "Não foi possível salvar os ajustes." });
    } finally {
      setSavingSettings(false);
    }
  };

  const addOffer = () =>
    run(async () => {
      const cents = toCents(draft.price);
      if (!Number.isFinite(cents)) throw new Error("Informe o preço, por exemplo 197,00.");
      await api("/v1/seller/offers", {
        method: "POST",
        body: JSON.stringify({ name: draft.name, brand: draft.brand, category: draft.category, description: draft.description, price_cents: cents, payment_url: draft.payment_url }),
      });
      setDraft(EMPTY);
      return "Oferta cadastrada.";
    });

  const toggle = (o: Offer) =>
    run(async () => {
      await api(`/v1/seller/offers/${o.id}`, { method: "PUT", body: JSON.stringify({ ...o, active: !o.active }) });
      return o.active ? "Oferta desativada." : "Oferta ativada.";
    });

  const remove = (o: Offer) =>
    run(async () => {
      if (!window.confirm(`Remover a oferta "${o.name}"?`)) return "Nada foi removido.";
      await api(`/v1/seller/offers/${o.id}`, { method: "DELETE" });
      return "Oferta removida.";
    });

  return (
    <>
      <h1>Vendedor IA</h1>
      <p className="muted">O vendedor só fala do que está cadastrado aqui. Preço e link de pagamento vêm sempre desta lista.</p>
      {note && (
        <div className={`alert ${note.kind}`} role="status">
          {note.text}
        </div>
      )}

      <h2>Ajustes</h2>
      <div className="card">
        {settings && !settings.ai_available && (
          <div className="alert">
            O modelo de IA ainda não está habilitado nesta instalação: com o vendedor ligado, as conversas vão
            para uma pessoa responder.
          </div>
        )}
        <label className="check">
          <input
            type="checkbox"
            disabled={!canEdit || !settings || savingSettings || !validPause}
            checked={settings?.ai_enabled ?? false}
            onChange={(e) => void saveSettings(e.target.checked)}
          />
          <span>Vendedor IA responde as mensagens recebidas</span>
        </label>
        {usage && (
          <p className="muted" aria-label="Uso da IA no mês">
            Respostas da IA neste mês: <strong>{usage.replies}</strong>
            {usage.limit !== null ? ` de ${usage.limit} do seu plano (${usage.percent}%)` : " (sem limite no seu plano)"}.
            {usage.limit !== null && usage.replies >= usage.limit &&
              " O limite foi atingido: as novas conversas vão para uma pessoa até o próximo mês."}
            {usage.limit !== null && usage.replies < usage.limit && (usage.percent ?? 0) >= 80 &&
              " Está perto do limite."}
          </p>
        )}
        {settings && settings.ai_enabled && settings.active_offers === 0 && (
          <div className="alert">Sem oferta ativa, toda conversa vai para uma pessoa. Cadastre uma abaixo.</div>
        )}
        <label htmlFor="manual-pause">Retomada após atendimento manual (minutos)</label>
        <input id="manual-pause" type="number" min={1} max={240} step={1} value={pauseMinutes}
          disabled={!settings || !canEdit || savingSettings}
          onChange={(e) => setPauseMinutes(Number(e.target.value))} />
        <p className="muted">Somente pausas temporárias de WhatsApp. Contatos pessoais e transferências de segurança não retornam automaticamente.</p>
        <label htmlFor="persona">Tom de voz (opcional)</label>
        <textarea
          id="persona"
          maxLength={600}
          disabled={!settings || !canEdit || savingSettings}
          value={persona}
          onChange={(e) => {
            setPersona(e.target.value);
            setSettingsFeedback(null);
          }}
        />
        {canEdit && (
          <div className="row">
            <button
              className="primary"
              disabled={!settings || savingSettings || !settingsChanged || !validPause}
              onClick={() => void saveSettings(settings?.ai_enabled ?? false)}
            >
              {savingSettings ? "Salvando..." : settingsFeedback?.kind === "ok" && !settingsChanged ? "✓ Salvo" : "Salvar ajustes"}
            </button>
            {settingsFeedback && (
              <span className={settingsFeedback.kind === "ok" ? "muted" : "alert bad"} role="status" aria-live="polite">
                {settingsFeedback.text}
              </span>
            )}
          </div>
        )}
      </div>

      <SandboxCard />
      <HandoffReportCard />

      <KnowledgeCard canEdit={canEdit} />

      {canEdit && (<>
        <h2>Importar cardápio</h2>
        <MenuImporter onChanged={load} />
      </>)}

      <h2>Ofertas</h2>
      {offers.length === 0 && <p className="muted">Nenhuma oferta ainda.</p>}
      {offers.map((o) => (
        <div className="card" key={o.id} style={{ marginBottom: 12 }}>
          <div className="top" style={{ marginBottom: 0 }}>
            <strong>{o.name}</strong>
            <span className={`badge ${o.active ? "connected" : "locked"}`}>{o.active ? "Ativa" : "Inativa"}</span>
          </div>
          <div>{brl(o.price_cents)}</div>
          {o.brand && <div className="muted">Marca: {o.brand}</div>}
          {o.category && <div className="muted">Categoria: {o.category}</div>}
          <div className="muted">{o.description}</div>
          <code>{o.payment_url}</code>
          <OfferPhotoGallery offer={o} canEdit={canEdit} onChanged={load} />
          {canEdit && (
            <div className="row">
              <button onClick={() => void toggle(o)}>{o.active ? "Desativar" : "Ativar"}</button>
              <button className="danger" onClick={() => void remove(o)}>
                Remover
              </button>
            </div>
          )}
        </div>
      ))}

      {canEdit && (
        <div className="card">
          <strong>Nova oferta</strong>
          <label htmlFor="o-name">Nome</label>
          <input id="o-name" value={draft.name} maxLength={120} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
          <label htmlFor="o-brand">Marca (opcional)</label>
          <input id="o-brand" value={draft.brand} maxLength={120} onChange={(e) => setDraft({ ...draft, brand: e.target.value })} />
          <label htmlFor="o-cat">Categoria (opcional)</label>
          <input id="o-cat" value={draft.category} maxLength={80} onChange={(e) => setDraft({ ...draft, category: e.target.value })} />
          <label htmlFor="o-desc">Descrição</label>
          <textarea id="o-desc" maxLength={1000} value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
          <label htmlFor="o-price">Preço (R$)</label>
          <input id="o-price" inputMode="decimal" value={draft.price} onChange={(e) => setDraft({ ...draft, price: e.target.value })} />
          <label htmlFor="o-url">Link de pagamento (https)</label>
          <input id="o-url" value={draft.payment_url} onChange={(e) => setDraft({ ...draft, payment_url: e.target.value })} />
          <div className="row">
            <button className="primary" onClick={() => void addOffer()}>
              Cadastrar oferta
            </button>
          </div>
        </div>
      )}
    </>
  );
}

export default function Page() {
  return (
    <Shell>
      <Seller />
    </Shell>
  );
}
