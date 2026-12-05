"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Shell, useMe } from "@/components/Shell";
import { api, type Channel, type ConversationDetail, type ConversationRow } from "@/lib/api";

const CHANNEL: Record<Channel, string> = { whatsapp: "WhatsApp", messenger: "Messenger", instagram: "Instagram" };

const STATUS: Record<ConversationRow["status"], string> = {
  bot: "Vendedor IA",
  human: "Aguardando pessoa",
  closed: "Encerrada",
};
const REASON: Record<string, string> = {
  ia_desligada: "Vendedor IA desligado",
  ia_indisponivel: "Modelo de IA indisponível",
  pediu_atendente: "Cliente pediu uma pessoa",
  sem_ofertas: "Sem oferta ativa",
  resposta_invalida: "Resposta da IA recusada pelas regras",
  limite_de_respostas: "Limite de respostas por hora",
  assinatura_inativa: "Assinatura inativa: vendedor IA pausado",
  operador_manual_temporario: "Atendimento manual temporário",
  contato_pessoal: "Contato pessoal — IA desativada",
};
const AUTHOR: Record<string, string> = {
  customer: "Cliente",
  bot: "Vendedor IA",
  human: "Equipe",
  recovery: "Recuperação",
  system: "Sistema",
};
// Timestamps come from the API as ISO-8601; render them in the user's local
// browser timezone, so the operator sees when each real message arrived.
const MESSAGE_DATE_TIME = new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short",
  timeStyle: "short",
});

function formatMessageTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Horário indisponível" : MESSAGE_DATE_TIME.format(date);
}

const DELIVERY: Record<string, string> = {
  queued: "na fila",
  sending: "enviando",
  sent: "enviada",
  delivered: "entregue",
  read: "lida",
  failed: "não enviada",
  uncertain: "envio sem confirmação — não reenviar",
};
const FAILURE: Record<string, string> = {
  janela_24h_fechada: "Passou de 24 h desde a última mensagem do cliente",
  assinatura_inativa: "Assinatura inativa: vendedor IA pausado",
  sem_id: "Contato sem identificação no canal",
  canal_sem_adaptador: "Canal sem envio habilitado",
  nao_contatar: "Contato pediu para não receber mensagens",
  canal_nao_conectado: "WhatsApp não conectado",
};

function Detail({ id, onChange }: { id: string; onChange: () => void }) {
  const me = useMe();
  const canEdit = me.tenant.role === "owner" || me.tenant.role === "admin";
  const isOwner = me.tenant.role === "owner";
  const [d, setD] = useState<ConversationDetail | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const detailRequest = useRef(0);
  const load = useCallback(() => {
    const request = ++detailRequest.current;
    api<ConversationDetail>(`/v1/inbox/${id}`).then((value) => {
      if (request === detailRequest.current) setD(value);
    }).catch((e: unknown) => {
      if (request !== detailRequest.current) return;
      setD(null);
      setText("");
      setError(e instanceof Error ? e.message : "Erro.");
    });
  }, [id]);
  useEffect(() => {
    load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") load();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [load]);

  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      ++detailRequest.current;
      setD(null);
      setText("");
      load();
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erro.");
    }
  };
  if (!d || (d.personal_contact && !isOwner)) return <div className="card muted">{error ?? "Carregando…"}</div>;
  return (
    <div className="card">
      <div className="top" style={{ marginBottom: 8 }}>
        <div>
          <strong>{d.name || "Sem nome"}</strong> <span className="muted">{d.phone}</span>{" "}
          <span className="badge">{CHANNEL[d.channel]}</span>
        </div>
        <span className={`badge ${d.status === "human" ? "pending" : ""}`}>{STATUS[d.status]}</span>
      </div>
      {d.personal_contact && <p className="muted">Contato pessoal: atendimento automático desativado.</p>}
      {d.manual_pause_until && !d.personal_contact && <p className="muted">Pausa manual até {formatMessageTime(d.manual_pause_until)}. Envios manuais pendentes podem prolongá-la.</p>}
      <div aria-label="Mensagens" style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 8, maxHeight: 360, overflowY: "auto" }}>
        {d.messages.map((m) => (
          <div key={m.id} style={{ justifySelf: m.direction === "in" ? "start" : "end", maxWidth: "85%" }}>
            <div className="muted" style={{ fontSize: 12 }}>
              {AUTHOR[m.author]}
              {m.direction === "out" && ` · ${DELIVERY[m.status] ?? m.status}`}
              {" · "}
              <time dateTime={m.created_at} title="Data e horário locais da mensagem">
                {formatMessageTime(m.created_at)}
              </time>
            </div>
            <div className="card" style={{ padding: "8px 10px" }}>
              {m.body}
            </div>
            {m.error && <div className="muted">{FAILURE[m.error] ?? m.error}</div>}
          </div>
        ))}
      </div>
      {d.status !== "closed" && (
        <>
          <label htmlFor="reply">Responder como equipe</label>
          <textarea id="reply" value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} disabled={!d.reply_allowed} />
          {d.evolution_manual_reply && (
            <div className="muted">
              WhatsApp Web (Evolution): resposta manual disponível para contato que já escreveu.
              Não envie mensagens não solicitadas; respeite pedidos de não contato.
            </div>
          )}
          {!d.reply_allowed && (
            <div className="muted">
              {d.window_open
                ? "Este contato não pode receber uma resposta manual no momento."
                : d.channel === "whatsapp"
                  ? "Fora da janela de 24 horas: a API oficial exige template aprovado. Na Evolution, confirme a conexão e se o contato já escreveu."
                  : "A Meta não permite resposta livre fora da janela de 24 horas."}
            </div>
          )}
          {!d.ai_enabled && (
            <div className="muted">
              O Vendedor IA está desligado nos ajustes da loja. Para automatizar o atendimento,
              ative em <Link href="/seller">Vendedor IA &gt; Ajustes</Link>.
            </div>
          )}
        </>
      )}
      <div className="row">
        {d.status !== "closed" && (
          <button
            className="primary"
            disabled={!d.reply_allowed || text.trim() === ""}
            onClick={() => void act(() => api(`/v1/inbox/${id}/reply`, { method: "POST", body: JSON.stringify({ body: text }) }))}
          >
            Enviar
          </button>
        )}
        {d.channel === "whatsapp" && canEdit && !d.personal_contact && (
          <button onClick={() => { if (window.confirm("Marcar como pessoal, ocultar da equipe e excluir do atendimento automático?")) void act(() => api(`/v1/inbox/${id}/status`, { method: "POST", body: JSON.stringify({ status: "personal" }) })); }}>
            Marcar contato pessoal
          </button>
        )}
        {d.status !== "bot" && (!d.personal_contact || (isOwner && d.channel === "whatsapp")) && (
          <button
            disabled={!d.ai_enabled}
            title={!d.ai_enabled ? "Ative o Vendedor IA nos ajustes da loja." : undefined}
            onClick={() => void act(() => api(`/v1/inbox/${id}/status`, { method: "POST", body: JSON.stringify({ status: "bot" }) }))}
          >
            {d.personal_contact ? "Remover exclusão e devolver à IA" : "Devolver ao vendedor IA"}
          </button>
        )}
        {d.status !== "closed" && (
          <button onClick={() => void act(() => api(`/v1/inbox/${id}/status`, { method: "POST", body: JSON.stringify({ status: "closed" }) }))}>
            Encerrar
          </button>
        )}
      </div>
      {error && (
        <div className="alert bad" role="status">
          {error}
        </div>
      )}
    </div>
  );
}

function Inbox() {
  const me = useMe();
  const isOwner = me.tenant.role === "owner";
  const [rows, setRows] = useState<ConversationRow[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [personalOnly, setPersonalOnly] = useState(false);
  const listRequest = useRef(0);
  const load = useCallback(() => {
    const request = ++listRequest.current;
    api<ConversationRow[]>(personalOnly && isOwner ? "/v1/inbox?status=personal" : "/v1/inbox").then((value) => {
      if (request !== listRequest.current) return;
      setRows(value);
      setOpen((current) => value.some((row) => row.id === current) ? current : null);
    }).catch(() => {
      if (request !== listRequest.current) return;
      setRows([]);
      setOpen(null);
    });
  }, [personalOnly, isOwner]);
  useEffect(() => {
    load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") load();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [load]);
  return (
    <>
      <h1>Conversas</h1>
      <p className="muted">Quem escreveu no WhatsApp. As que precisam de uma pessoa aparecem primeiro.</p>
      {isOwner && <label className="check"><input type="checkbox" checked={personalOnly} onChange={(e) => { ++listRequest.current; setOpen(null); setRows(null); setPersonalOnly(e.target.checked); }} /> Exibir conversas pessoais</label>}
      {rows && rows.length === 0 && <div className="alert">Nenhuma conversa ainda. Elas aparecem quando um cliente escreve para o seu número.</div>}
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 8 }}>
        {(rows ?? []).filter((r) => Boolean(r.personal_contact) === (isOwner && personalOnly)).map((r) => (
          <div key={r.id}>
            <button
              style={{ width: "100%", textAlign: "left" }}
              aria-expanded={open === r.id}
              onClick={() => setOpen(open === r.id ? null : r.id)}
            >
              <strong>{r.name || r.phone}</strong> <span className="badge">{CHANNEL[r.channel]}</span>{" "}
              <span className={`badge ${r.status === "human" ? "pending" : ""}`}>{r.personal_contact ? "Contato pessoal" : STATUS[r.status]}</span>
              <div className="muted">
                {r.handoff_reason && r.status === "human" ? `${REASON[r.handoff_reason] ?? r.handoff_reason} · ` : ""}
                {r.preview}
                {" · "}
                <time dateTime={r.last_message_at} title="Última mensagem no horário local">
                  {formatMessageTime(r.last_message_at)}
                </time>
              </div>
            </button>
            {open === r.id && <Detail id={r.id} onChange={load} />}
          </div>
        ))}
      </div>
    </>
  );
}

export default function Page() {
  return (
    <Shell>
      <Inbox />
    </Shell>
  );
}
