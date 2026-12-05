"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type PaymentProvider = "asaas" | "mercadopago" | "pagbank" | "pagarme" | "picpay";
const PAYMENT_LABELS: Record<PaymentProvider, string> = {
  asaas: "Asaas", mercadopago: "Mercado Pago", pagbank: "PagBank",
  pagarme: "Pagar.me", picpay: "PicPay",
};
type Account = {
  provider: PaymentProvider; configured: boolean; verified: boolean;
  mode?: "sandbox" | "production"; delivery_fee_cents?: number;
  webhook_url?: string;
  accounts?: {provider: PaymentProvider; mode: string; verified: boolean; active: boolean}[];
};

export function PaymentAccountSettings() {
  const canEdit = true;
  const [account, setAccount] = useState<Account | null>(null);
  const [mode, setMode] = useState<"sandbox" | "production">("production");
  const [provider, setProvider] = useState<PaymentProvider>("asaas");
  const [apiKey, setApiKey] = useState("");
  const [webhookToken, setWebhookToken] = useState("");
  const [fee, setFee] = useState("0,00");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  useEffect(() => {
    api<Account>("/v1/merchant/account").then(setAccount).catch((e: unknown) =>
      setFeedback(e instanceof Error ? e.message : "Não foi possível consultar a conta."));
  }, []);
  async function connect() {
    if (!/^\d{1,6}(,\d{1,2})?$/.test(fee.trim())) {
      setFeedback("Taxa de entrega inválida."); return;
    }
    setBusy(true);
    try {
      const saved = await api<Account>("/v1/merchant/account", {
        method: "PUT",
        body: JSON.stringify({
          provider, mode, access_token: apiKey.trim(), webhook_token: webhookToken.trim(),
          delivery_fee_cents: Math.round(Number(fee.trim().replace(",", ".")) * 100),
        }),
      });
      setAccount(saved);
      setApiKey(""); setWebhookToken("");
      setFeedback("Conta verificada. Confira as instruções de webhook.");
    } catch (e) {
      setFeedback(e instanceof Error ? e.message : "Operação não concluída.");
    } finally {
      setBusy(false);
    }
  }
  return <>
    {feedback && <div role="status" className="alert">{feedback}</div>}
    <section className="card">
      <h2>Conta de recebimento</h2>
      <p className="muted">{account?.verified
        ? `${PAYMENT_LABELS[account.provider]} verificado — ambiente ${account.mode === "production" ? "produção real" : "sandbox de testes"}.`
        : "Ainda não há uma conta de pagamentos verificada para gerar cobranças."}</p>
      {account?.accounts && account.accounts.length > 0 && (
        <p className="muted">Contas vinculadas: {account.accounts.map((a) =>
          `${PAYMENT_LABELS[a.provider]} (${a.active ? "ativa" : "preservada para conciliação"})`).join(" · ")}</p>
      )}
      {account?.webhook_url && (
        <label>URL de webhook do provedor ativo
          <input readOnly value={account.webhook_url} />
        </label>
      )}
      <p className="muted">Use credenciais de seu estabelecimento, nunca de terceiros. As chaves são criptografadas e não aparecem aqui após o cadastro. Configure o webhook conforme o provedor; a confirmação não aceita comprovantes ou prints.</p>
      {canEdit && (
        <div className="card" style={{ padding: 12 }}>
          <label>Provedor de pagamento
            <select value={provider} disabled={busy}
              onChange={(e) => { setProvider(e.target.value as PaymentProvider); setApiKey(""); setWebhookToken(""); }}>
              {Object.entries(PAYMENT_LABELS).map(([id, name]) =>
                <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          <label>Ambiente
            <select value={mode} disabled={busy} onChange={(e) => setMode(e.target.value as "sandbox" | "production")}>
              <option value="sandbox">Sandbox — testes sem dinheiro real</option>
              <option value="production">Produção — cobranças reais</option>
            </select>
          </label>
          <label>{provider === "picpay" ? "Credenciais PicPay (client_id:client_secret)" : "Chave de API do estabelecimento"}
            <input type="password" autoComplete="off" value={apiKey} disabled={busy}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={provider === "picpay" ? "client_id:client_secret" : "Chave privada da conta do lojista"} />
          </label>
          <label>{provider === "mercadopago" ? "Assinatura secreta do webhook Mercado Pago" :
            provider === "picpay" ? "API Key de notificação PicPay" : "Token de webhook independente"}
            <input type="password" autoComplete="off" value={webhookToken} disabled={busy}
              onChange={(e) => setWebhookToken(e.target.value)} placeholder="32 caracteres ou mais" />
          </label>
          <p className="muted">{provider === "pagbank"
            ? "No PagBank, ative a chave pública de webhook para validação ECDSA. O processamento usa também consulta à API oficial."
            : provider === "pagarme"
              ? "No Pagar.me, cadastre a URL individual e secreta no painel. O evento é apenas um aviso: o pagamento é verificado na API."
              : "O webhook só dispara a verificação. A confirmação financeira ocorre após consultar o provedor."}</p>
          <label>Taxa legada (entregas novas usam áreas de CEP) — R$
            <input inputMode="decimal" value={fee} disabled={busy}
              onChange={(e) => setFee(e.target.value)} placeholder="0,00" />
          </label>
          <button className="primary" disabled={busy || !apiKey || !webhookToken}
            onClick={() => void connect()}>Verificar e salvar conta de recebimento</button>
        </div>
      )}
    </section>

  </>;
}
