# AtendeVendeIA (repositório `fm-vendedor-recuperacao-vendas`)

SaaS que atende clientes e recupera vendas pelo WhatsApp, conduzindo a conversa até o link de pagamento
do cliente (V1), pelo WhatsApp, Messenger e Instagram. Cobrança e anúncios ficam para fases seguintes; checkout, Pix,
endereço e entrega são V2 (ADR-0002). Produto comercial da F&M Tecnologia, **Web First** (uma única construção).

## Continuidade atual — AnaClara institucional (08/12/2026)

Para a construção institucional AnaClara V1, PR #172 e widget FM PR #32, consultar
[cronograma e matriz de certificação PR4](docs/ANACLARA_CERTIFICATION_PR4.md)
e [continuidade](docs/CONTINUIDADE.md). O estado do bloco, SHAs, testes, achados
e próximas ações estão centralizados nessa matriz. Gate 0 NO-GO: homologação
controlada não equivale à autorização de lançamento. Não confundir com o
cronograma do SaaS comercial em outro repositório.

## Estado histórico da construção inicial (outubro de 2026)

Blocos 1 (fundação), 2 (eventos e recuperação), 3 (conversas e vendedor IA), 4 (oportunidades próprias) 5 (adaptador Gemini), 6 (limites e custo), 7 (WhatsApp real e templates da Meta), 8 (guia de conexão e checklist de lançamento) 9 (alertas, backup e restauração), 11 (Messenger e Instagram), 12 (ciclo de vida da assinatura), 13 (relatórios de recuperação), 14 (captura de eventos reais), 15 (prontidão de subida) e 16 (primeiros passos guiados) 17 (qualidade do vendedor IA), 18 (privacidade e LGPD) e 19 (segurança e limites de abuso) e 20 (operação da plataforma) concluídos, tudo contra simuladores ou servidor falso. Ver `docs/00_GATE_WEB_FIRST.md` para o que está pronto e o que falta.

| Peça | Estado |
|---|---|
| API `/v1` (FastAPI), login Google, sessão, planos, central de conexões | Feito e testado |
| Banco Postgres com isolamento por cliente (RLS), migrations, auditoria | Feito e testado |
| Credenciais de clientes cifradas (AES-256-GCM, com rotação de chave) | Feito e testado |
| Painel web (Next.js): login, visão geral, conexões | Feito; testado em celular, tablet e desktop |
| Integrações reais (Meta, Cakto, Hotmart, IA) | Código de WhatsApp e Gemini feito contra servidor falso; **nada validado com conta real** |
| Recebimento de eventos Cakto/Hotmart (segredo, dedupe, reprocesso) | Cakto: assinatura, dedupe e campos conforme a documentação oficial, testados com payloads de exemplo dela; Hotmart: **suposições** (documentação inacessível). Nada visto com evento real |
| Motor de recuperação (carrinho, PIX, boleto, recusa), worker, opt-out, janela de silêncio, limite diário | Feito e testado; envio real pelo WhatsApp existe mas fica **desligado** (`FM_WHATSAPP_LIVE`); simulador em dev/teste |
| Compra do próprio SaaS cria cliente, plano e convite | Feito e testado com payloads sintéticos |
| Ciclo de vida da assinatura: ativa, em atraso (carência configurável), suspensa, cancelada, reembolsada; pausa de envios e vendedor IA sem apagar dado; tela "Meu plano" | Feito e testado com eventos **sintéticos**; nomes e ordem dos eventos reais de assinatura **não confirmados**; carência padrão de 3 dias é **provisória** |
| Tela "Recuperação" (ajustes com consentimento, sequências, templates, bloqueios, casos) | Feito; testado em celular, tablet e desktop |
| Entrada do WhatsApp (assinatura, mensagens, status de entrega, "SAIR"), fila de saída, conversas | Feito e testado com payloads sintéticos no formato documentado pela Meta; **não testado com conta real** |
| Vendedor IA: ofertas do cliente, porta de modelo, limites (preço/link só do cadastro), transferência para pessoa | Feito e testado com **simulador**; adaptador do Gemini feito e testado contra servidor falso; **falta validar com a chave real (`ai-check`)** |
| Telas Conversas e Vendedor IA | Feito; testado em celular, tablet e desktop |
| Oportunidades próprias para comércio local: conversa que esfriou, registro avulso, planilha CSV, "vendido/perdi" | Feito e testado; sem integração externa (o dado já está no sistema) |
| Limite mensal de IA por plano (dado), medição de uso, limite diário de contatos novos por número | Feito e testado; **valores dos planos são provisórios** |
| WhatsApp Cloud API real: envio de template/texto, envio de templates para aprovação, sincronização de status, teste real da conexão | Feito e testado contra **servidor falso** (formato da documentação da Meta); **desligado por padrão; falta validar com conta real** |
| Messenger e Instagram (mensagens diretas): entrada com assinatura, conversa, vendedor IA, opt-out, fila de saída, teste de conexão | Feito e testado contra **servidor falso** (formato da documentação da Meta); envio real **desligado por padrão** (`FM_WHATSAPP_LIVE`); **não testado com conta real**. A recuperação por template segue só no WhatsApp |
| Relatórios de recuperação: funil, valor recuperado, por período, produto, sequência, origem e dia; planilha CSV | Feito e testado com dados **sintéticos**; são números do próprio sistema, não medidos em produção |
| Captura segura de eventos reais da Cakto/Hotmart (desligada por padrão, cifrada, sem segredos, expira) e conferência campo a campo com o normalizador (CLI e tela) | Feito e testado com eventos **sintéticos**; **nenhum evento real foi capturado ainda**; Hotmart segue com suposições |
| Prontidão de subida: `preflight` (configuração, chave, banco, papéis, RLS, migrations), `smoke` (ambiente no ar, sem login), ensaio de backup, subida, rollback e nova subida em Postgres local, blueprints do Render conferidos contra o código | Feito e testado **localmente**; **nada foi subido** (Render suspenso de propósito) e nada foi rodado em ambiente real |
| Primeiros passos guiados: lista do que falta para atender e vender (WhatsApp testado, oferta, consentimento, mensagens aprovadas, tom de voz, plataforma de vendas), calculada do estado real; ligar a recuperação sem WhatsApp conectado, ou o vendedor IA sem oferta ativa, é barrado | Feito e testado com simulador; é regra do próprio sistema, não valida nada com conta real |
| Qualidade do vendedor IA: 12 conversas sintéticas de avaliação (`ai-eval`), tela "Testar conversa" (simulação sem envio, sem gravar e sem contar no limite) e relatório de transferências por motivo | Feito e testado com **simulador** e com o adaptador do Gemini num servidor falso; **não avalia o modelo real** (isso exige a chave: `ai-eval --real`, chamadas pagas) |
| Privacidade (LGPD): exportar e apagar os dados de um contato, retenção configurável por cliente com limpeza automática, registro de consentimento (quem, quando, origem), exclusão da conta com carência, tela "Privacidade" | Feito e testado com simulador. Prazos (retenção de 365 dias, carência de 30) são **provisórios**; texto jurídico de termos e privacidade **pendente** (P8); o bloqueio de contato guarda só o identificador, **não** em forma não reversível |
| Segurança da borda: limite de taxa (login, exportações, webhooks recusados), limite de corpo, cabeçalhos de segurança na API e no painel, sessões limitadas e "sair de todos os aparelhos", auditoria de dependências; modelo de ameaças em `docs/SEGURANCA.md` | Feito e testado com simulador; o limite por IP atrás do proxy do Render **não foi confirmado**; **nenhum teste de invasão real foi feito** |
| Operação da plataforma: área de administração da F&M (lista de clientes, saúde, métricas, suspender, reativar, trocar plano, renovar convite, tudo auditado, sem conversa nem credencial), `metrics`, `loadtest`, ID de requisição em toda resposta, runbook de incidentes | Feito e testado com simulador; convite de administrador só pela linha de comando; o teste de carga dá números **da máquina de teste**, não de produção; não há alerta por e-mail nem serviço externo de observabilidade |
| Conexão com o FM Command (centro de controle da F&M): `GET /v1/control-plane/fmcc/health` e `/snapshot` por token de serviço, só leitura, só agregados, desligada por padrão | Lado do AtendeVendeIA feito e testado contra o contrato; **o conector do lado do FM Command não existe** e **nenhuma chamada real foi feita** (`docs/FM_COMMAND_INTEGRACAO.md`) |
| Canal "web" (widget de chat embutido em site, mesmo vendedor IA, ofertas e conhecimento do cliente) | Feito e testado contra Postgres real (migração `0028`, ruff, mypy strict, pytest, todos passando) com simulador; desligado por padrão (`FM_WEB_CHAT_ENABLED`); CORS e limite de taxa próprios (só as origens de `FM_WEB_CHAT_ORIGINS`); **nenhum tenant real provisionado e nenhuma chamada feita com chave de IA real neste canal** |
| Cobrança própria, anúncios | **Não feito** (fora do escopo atual) |

Contas e configurações externas ainda pendentes: ver `docs/PENDENCIAS_EXTERNAS.md`. Roteiro e critérios de lançamento: `docs/LANCAMENTO_MVP.md`. Criar o staging no Render: `docs/STAGING_RENDER.md`. Encaixe futuro com o Core: `docs/adr/0002-encaixe-com-o-core-v2.md`.

## Estrutura

```
apps/api   API Python (FastAPI) + migrations SQL
apps/web   Painel Next.js (TypeScript)
docs/      Gate Web First, arquitetura, ADRs, operação
scripts/   Bootstrap do banco
```

## Rodar localmente

```bash
# 1. Banco (Postgres 16) e papéis
docker compose up -d db
psql postgresql://postgres:dev_admin_only@localhost:5432/postgres \
  -v owner_pw=dev_owner_only -v app_pw=dev_app_only -f scripts/db/bootstrap_roles.sql
psql postgresql://postgres:dev_admin_only@localhost:5432/postgres -c "CREATE DATABASE fm_dev OWNER fm_owner"

# 2. API
cd apps/api && python -m venv ../../.venv && . ../../.venv/bin/activate && pip install -e ".[dev]"
export FM_ENV=dev FM_SECRETS_KEYS="$(python -m fm_seller.cli gen-key)"
python -m fm_seller.cli migrate
python -m fm_seller.cli create-tenant --name "Minha Loja" --email voce@exemplo.com --plan fase-1
uvicorn fm_seller.api.app:create_app --factory --port 8000

# 3. Painel
cd apps/web && npm ci
NEXT_PUBLIC_API_URL=http://localhost:8000 NEXT_PUBLIC_DEV_LOGIN=1 npm run dev
```

Em dev o login simulado aceita o e-mail do convite criado acima. **Nunca** ligue `NEXT_PUBLIC_DEV_LOGIN`
em staging ou produção; a API também recusa o verificador simulado nesses ambientes.

## Qualidade

```bash
cd apps/api && ruff check . && ruff format --check . && mypy && pytest
cd apps/web && npm run typecheck && npm run lint && npm run build
cd apps/web && PLAYWRIGHT_CHROMIUM_PATH=... npx playwright test   # celular, tablet e desktop
```

Regras do repositório em `AGENTS.md`.
