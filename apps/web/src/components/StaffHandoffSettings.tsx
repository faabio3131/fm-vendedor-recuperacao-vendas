"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

const ENDPOINT = "/v1/connections/staff-handoff";
const DEFAULT_PHONE_PREFIX = "+55 ";
type AlertSettings = {
  configured?: boolean;
  enabled: boolean;
  masked_phone: string | null;
  window_open: boolean;
};

export function StaffHandoffSettings() {
  const [settings, setSettings] = useState<AlertSettings | null>(null);
  const [phone, setPhone] = useState(DEFAULT_PHONE_PREFIX);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ error: boolean; text: string } | null>(null);
  const configured = settings?.configured ?? (settings?.enabled ? true : undefined);
  const input = phone.trim();
  const enteredDigits = input.replace(/[+ ()-]/g, "");
  const digits = !input.startsWith("+") && /^[1-9]\d{9,10}$/.test(enteredDigits)
    ? `55${enteredDigits}` : enteredDigits;
  const numberValid = /^\+?[\d ()-]+$/.test(input) && (digits.startsWith("55")
    ? /^55[1-9]\d{9,10}$/.test(digits) : /^[1-9]\d{9,14}$/.test(digits));

  useEffect(() => {
    let active = true;
    api<AlertSettings>(ENDPOINT).then((value) => {
      if (active) setSettings(value);
    }).catch(() => {
      if (active) setFeedback({ error: true, text: "Não foi possível consultar os avisos. Reabra a área restrita para tentar novamente." });
    });
    if (window.location.hash === "#avisos-atendimento") {
      document.getElementById("avisos-atendimento")?.scrollIntoView();
    }
    return () => { active = false; };
  }, []);

  async function save(remove: boolean) {
    if (busy || !settings || (!remove && (!numberValid || !consent))) return;
    setBusy(true);
    setFeedback(null);
    try {
      setSettings(await api<AlertSettings>(ENDPOINT, {
        method: "PUT",
        body: JSON.stringify({
          phone: remove ? null : `+${digits}`,
          consent_confirmed: !remove && consent,
        }),
      }));
      setPhone(DEFAULT_PHONE_PREFIX);
      setConsent(false);
      setFeedback({
        error: false,
        text: remove ? "Avisos desativados." : "Número salvo. Nenhuma mensagem foi enviada ao salvar.",
      });
    } catch (err: unknown) {
      setFeedback({ error: true, text: err instanceof Error ? err.message : "Não foi possível salvar os avisos." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" id="avisos-atendimento" aria-labelledby="staff-handoff-title">
      <h2 id="staff-handoff-title">Avisos de atendimento humano</h2>
      <p>Quando alguém pedir uma pessoa, a equipe pode receber no WhatsApp um aviso com link para a fila. O aviso não inclui o nome, o telefone nem a conversa do cliente. Um número marcado como pessoal continua fora da fila e da IA, mesmo com os avisos ligados.</p>
      <p className="muted">Salve o WhatsApp interno autorizado da equipe. Depois, peça ao responsável que envie “ativar avisos” pelo número cadastrado para o WhatsApp da empresa. Para parar os avisos, envie “SAIR” por texto. Áudios não ativam nem cancelam avisos. Ele não precisa pedir atendimento nem entrar na fila. A entrega depende de um canal de envio habilitado e de uma janela de resposta válida.</p>
      {settings?.enabled && (
        <p>
          <strong>Destino: {settings.masked_phone ?? "número cadastrado"}</strong>{" "}
          <span className="muted">{settings.window_open ? "Janela de resposta aberta." : "Janela de resposta fechada: envie “ativar avisos” do WhatsApp cadastrado para o WhatsApp da empresa."}</span>
        </p>
      )}
      {configured === false && <p className="muted"><strong>Nenhum número cadastrado.</strong> Salve o WhatsApp autorizado do responsável para ativar os avisos.</p>}
      {settings && configured === undefined && <p className="muted">Não foi possível confirmar se há um número cadastrado. Reabra a área restrita para consultar.</p>}
      {configured && !settings?.enabled && (
        <p className="muted"><strong>Número cadastrado, mas indisponível para avisos.</strong> Verifique se o número está bloqueado para mensagens ou cadastre outro responsável.</p>
      )}
      {configured && <p className="muted">Desativar bloqueia avisos ainda não despachados. Envios já iniciados não podem ser recolhidos.</p>}
      {!settings && !feedback && <p role="status">Carregando ajustes de aviso…</p>}
      <form onSubmit={(event) => { event.preventDefault(); void save(false); }}>
        <label>
          WhatsApp do responsável
          <input type="tel" inputMode="tel" autoComplete="off" maxLength={24} value={phone}
            aria-describedby="staff-handoff-phone-help" disabled={busy || !settings}
            onChange={(event) => setPhone(event.target.value)}
            onPaste={(event) => {
              const pasted = event.clipboardData.getData("text").trim();
              if (phone === DEFAULT_PHONE_PREFIX && /^\+\d[\d ()-]*$/.test(pasted) && pasted.length <= 24) {
                event.preventDefault();
                setPhone(pasted);
              }
            }} />
        </label>
        <p id="staff-handoff-phone-help" className="muted">Brasil: digite DDD e número após o +55. Para outro país, substitua pelo número completo com + e o DDI.</p>
        <label className="row">
          <input type="checkbox" checked={consent} disabled={busy || !settings}
            onChange={(event) => setConsent(event.target.checked)} />
          Confirmo que este número é interno e que a pessoa autorizou receber avisos.
        </label>
        <div className="row">
          <button className="primary" disabled={busy || !settings || !numberValid || !consent}>Salvar número</button>
          {configured && <button type="button" disabled={busy} onClick={() => void save(true)}>Desativar avisos</button>}
          <Link href="/inbox">Abrir fila de conversas</Link>
        </div>
      </form>
      {feedback && <p role={feedback.error ? "alert" : "status"} className={`alert ${feedback.error ? "bad" : "ok"}`}>{feedback.text}</p>}
    </section>
  );
}
