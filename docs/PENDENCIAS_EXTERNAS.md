# Pendências externas (contas e configurações fora do código)

Tudo aqui depende de conta, chave ou decisão fora do repositório. **A construção não espera por isto:** o
código roda contra simuladores. Cada item diz o que ele destrava e como validar quando existir.
Status: `PENDENTE` · `FEITO` (com data). Quem muda o status é o Fábio ou o Engenheiro Sênior após validar.

Regra: nenhuma chave entra no repositório. Valores vão para variáveis de ambiente (Render) ou para a central
de conexões de cada cliente.

## Complemento vigente — AnaClara institucional, 09/12/2026

A [matriz de certificação PR4](ANACLARA_CERTIFICATION_PR4.md) é a fonte
de verdade das pendências atuais de lançamento da AnaClara. Em particular:
Gemini real (P2) permanece bloqueado por HTTP 503 na jornada de preços V2;
faturamento postergado pelo Diretor e contingência interna aprovada na CI 48129530623;
infraestrutura (P3) já existe na Contabo; remapeamento/rollback foi aprovado
em ensaio isolado com backup real e modelo simulado em 08/12, sem ativação
em produção. P5 exige evidência de backup
offsite cifrado e restauração off-host (backup real e restauração local aprovados em 08/12); o piloto Evolution precisa de
destinatário de teste autorizado pelo Diretor em 08/12 e consulta local confirmou
cadastro, contato não privado e não suprimido; falta revalidar estado/pausa e
comprovar ambiente de homologação isolado antes das jornadas reais. Sete cenários
integrados com provedores simulados aprovados na CI 48213751281 (histórica).
Teste real legado confirmou recebimento, resposta, inbox e leitura, mas falhou na
identificação do plano Essencial. Correção interna no backend #172: CI #630
falhou no mypy antes dos testes; nova CI integral e reteste real ainda exigidos.
CI #631 verde no checkpoint da correção de preços; CI #632 falhou no Ruff format.
A reserva OpenAI foi autorizada como segunda opção de texto institucional.
CI #633: 1485 PASS, 1 FAIL na allowlist de rede; E2E não executado.
Nova candidata inclui entrada específica revisada e regressões de destino fixo.
Cadastro ai_model não ativa o provedor institucional.
CI #634 PASS (1488 API + 96 E2E); novas jornadas V2 e diagnóstico OpenAI
aguardam CI própria. CI #635 falhou no Ruff E501 antes do mypy e Pytest;
correção de formatação publicada, nova CI obrigatória. F09 independente fica ao final da construção por decisão
do Diretor, antes do release. Faltam modelo/chave real, crédito, privacidade e orçamento
aprovados e homologação controlada dos dois fornecedores. Nova regressão real de
seleção contextual de opções jurídicas: correção candidata, nova CI e reteste
real pendentes. Não confundir esses testes legados com homologação V2. Catálogo e
11 checkouts foram conferidos sem compra; conexão Evolution open não prova
entrega de mensagens. A execução interna continua sem depender dessas
autorizações, mantendo Gate 0 NO-GO. As linhas históricas abaixo abrangem
também o SaaS geral; não inferir que todos os itens foram encerrados pela
reconciliação da AnaClara.

## Plataforma (F&M)

| # | Item | Status | Destrava | Como validar |
|---|---|---|---|---|
| P1 | Google Cloud: tela de consentimento + OAuth Client ID (web). Variável `FM_GOOGLE_CLIENT_ID` e `NEXT_PUBLIC_GOOGLE_CLIENT_ID`. **Staging FEITO** (projeto `atendevendeia-staging`, cliente OAuth web com origem `https://fm-seller-web.onrender.com`, app em "Testando" com o Gmail do Diretor como usuário de teste; login real testado em 07/10/2026, ver `docs/TESTES_REAIS_REGISTRO.md`). **Produção (quando a hospedagem existir):** (1) acrescentar a origem do painel de produção no mesmo cliente; (2) em Branding, links da Política de Privacidade e dos Termos publicados; (3) mudar o app de "Testando" para "Em produção" (sem isso só entram os e-mails de teste, até 100; só e-mail e perfil, sem escopo sensível, a confirmar na tela) | STAGING FEITO; produção PENDENTE | Login real de clientes | Entrar com um Gmail que não está na lista de teste; e-mail não verificado deve ser recusado |
| P2 | Chave do Gemini (`FM_AI_API_KEY`, API e worker) e modelo (`FM_AI_MODEL`). **Decisão de 08/10/2026: manter `gemini-3.1-flash-lite` (`FM_AI_MODEL` no Render) até a produção avançada**; reavaliar o `gemini-3.8-flash` com a cota ampliada (4 tentativas deram 429/503) antes de 31/12/2026 | PARCIAL | Vendedor IA real | `python -m fm_seller.cli ai-check` termina com `RESULTADO: OK` e `ai-eval --real` sem falha de segurança; conferir tokens por resposta (o `ai-check` imprime) e o preço em `docs/LANCAMENTO_MVP.md` §2.4 (sobe em 01/01/2027) |
| P3 | Hospedagem: **staging** no Render grátis (decisão de 05/10/2026; sem worker, ver `docs/STAGING_RENDER.md`) e **produção** em provedor no exterior (decisão de 08/10/2026; provável Render, ainda não fechado). **Alternativa mais barata preparada: um servidor Hetzner, arquivos e passo a passo em `docs/HETZNER_PRODUCAO.md` (backup e restauração testados; compose, HTTPS e deploy ainda não executados)**: API, worker, painel, Postgres gerenciado, domínio e HTTPS (`render.yaml` é rascunho; **suspenso de propósito até o item B1 do `docs/PLANO_FASE_STAGING.md`**) | PENDENTE | Ambiente de staging/produção | `cli preflight` e `cli smoke` sem crítico, `/health` ok, migrations aplicadas, `FM_ENV=staging` sobe sem erro de configuração |
| P4 | Papéis do Postgres de produção (`fm_owner`, `fm_app`) e chave de cifragem (`gen-key`) guardada em cofre, com cópia de segurança separada | PENDENTE | Credenciais de clientes seguras | Perder a chave perde as credenciais: testar restauração antes de ter cliente |
| P5 | Backups do banco e alertas (webhook parado, fila, falha de envio) | PENDENTE | Operar com clientes | Restaurar um backup em banco de teste |
| P6 | Cakto: cadastrar o produto SaaS (assinatura), segredo do webhook (`FM_PLATFORM_CAKTO_SECRET`), `map-product` | PENDENTE | Venda automática do SaaS na Cakto | Compra de teste cria cliente, plano e convite; conferir se a assinatura `X-Cakto-Signature` valida com o evento real (formato já alinhado à documentação); capturar um ciclo real de assinatura (atraso, recuperação, cancelamento, reembolso) e conferir nomes e ordem dos eventos |
| P7 | Hotmart: idem (`FM_PLATFORM_HOTMART_HOTTOK`) | PENDENTE | Venda automática do SaaS na Hotmart | Idem; a documentação oficial da Hotmart não pôde ser lida: colar a página de webhook ou um evento real e **confirmar cabeçalho, nomes de evento e campos** (hoje são suposições) |
| P8 | Termos de uso, política de privacidade e papel de operador de dados (LGPD). **Termos e Política de Privacidade: aprovados pelo Diretor e publicados no site (05/10/2026; atualizados em 08/10/2026 para hospedagem no exterior e voz). Por decisão do Diretor, sem revisão de advogado** (a transferência internacional do art. 33 da LGPD consta). **Acordo de Operador de Dados: pontos em aberto preenchidos e aprovados pelo Diretor em 09/10/2026 (aviso de novo suboperador 15 dias; auditoria 1 vez por ano; teste de invasão: constar que não houve); publicado no site em `/acordo/` (09/10/2026), com link no rodapé e nos Termos (aceite pelo contrato dos Termos, sem caixa de aceite no painel)** | TERMOS E PRIVACIDADE PUBLICADOS; TERMOS, PRIVACIDADE E ACORDO PUBLICADOS | Vender legalmente | Link dos documentos no login e na área de conexões. A tela Privacidade já tem o espaço (hoje diz "PENDENTE"); exportar, apagar, retenção e exclusão da conta já existem e foram testados só com dados sintéticos |
| P9 | Contador: obrigações fiscais das vendas do SaaS. **Em andamento com o Diretor e o contador.** A F&M Tecnologia LTDA (CNPJ 07.109.248/0001-57) já consta nos Termos e no rodapé do site | EM ANDAMENTO (Diretor) | Segurança fiscal | Orientação por escrito do contador |
| P10 | Verificação de empresa na Meta (o CNPJ da F&M Tecnologia já existe: 07.109.248/0001-57) | PENDENTE (não bloqueia) | Futuro: Tech Provider / Embedded Signup | Só necessário para conectar o WhatsApp do cliente com poucos cliques |
| P12 | Conexão com o FM Command: gerar `FM_FMCC_CONTROL_PLANE_TOKEN` (mín. 32 caracteres, cofre) na API do AtendeVendeIA e implementar o conector `atendevendeia-v1` no repositório do FM Command (`docs/FM_COMMAND_INTEGRACAO.md`) | PENDENTE | Ver o AtendeVendeIA no centro de controle (assinaturas, saúde, indisponível onde não há fonte) | `health` verde e `snapshot` com fatos puxados pelo conector do FM Command, com os dois lados no ar em HTTPS; só então marcar como conectado |
| P11 | `FM_WHATSAPP_LIVE=true` (API e worker) e versão da Graph API (`FM_META_GRAPH_VERSION`) | PENDENTE | Envio real, teste real da conexão e templates na Meta | Só depois dos testes 1 a 3 abaixo, com conta real |
| P13 | Canal "web" (widget de chat nos 4 sites institucionais da FM): aplicar a migração `0028_canal_web.sql` no banco real; criar/provisionar um tenant por site (ou um tenant só com várias ofertas) com ofertas e `knowledge_items` reais; definir `FM_WEB_CHAT_TENANTS` (site:uuid), `FM_WEB_CHAT_ORIGINS` (os 4 domínios https) e `FM_WEB_CHAT_ENABLED=true`; decidir se usa a mesma `FM_AI_API_KEY`/modelo do AtendeVendeIA ou uma própria; depois, só apontar `apiBase` do widget (`fm-chat-widget.js`, já presente nos 4 sites em PRs separadas) para `https://<host>/v1/web` | PENDENTE | Chat automatizado real nos sites da FM, Iron Fit, Kordena e NFCore | Testado localmente com simulador e Postgres real (ruff, mypy, pytest); falta `ai-check`/validação com chave real e um tenant de verdade |

## Por cliente (cada cliente configura o dele, sem mudar código)

| # | Item | Status | Observação |
|---|---|---|---|
| C1 | Conta Meta Business, app e WhatsApp Business Account com número próprio | PENDENTE por cliente | Número já em uso no app WhatsApp Business pode exigir coexistência/migração: **a verificar** |
| C2 | Cadastrar na central de conexões: ID do número, ID da conta, token, segredo do app; colar a URL de callback e o token de verificação na Meta | PENDENTE por cliente | Segredo do app é obrigatório (assinatura dos webhooks) |
| C3 | Templates (`carrinho_*`, `pix_*`, `boleto_*`, `recusada_*`, `orcamento_*`, `conversa_*`) enviados para aprovação pelo painel e aprovados pela Meta | PENDENTE por cliente | Envio e sincronização existem, mas só contra servidor falso; precisa de `FM_WHATSAPP_LIVE` |
| C4 | Declarar consentimento dos contatos e ligar a recuperação | PENDENTE por cliente | Feito no painel, em Recuperação → Ajustes |
| C5 | Cadastrar ofertas (preço e link https) | PENDENTE por cliente | Sem ofertas ativas o vendedor IA passa a conversa para uma pessoa |
| C6 | Messenger e Instagram: página do Facebook e conta profissional do Instagram ligadas ao app Meta; ID, token de acesso e segredo do app cadastrados na central de conexões; URL de callback e token de verificação colados na Meta | PENDENTE por cliente | Permissões de mensagens e a revisão do app pela Meta podem ser exigidas fora do modo de teste: **a verificar**. Envio real exige `FM_WHATSAPP_LIVE` |

## F06 — OpenAI real e resposta determinística, 09/12/2026

OpenAI GPT-6 Luna: teste direto sintético PASS, HTTP 200, 173 tokens de
entrada/43 de saída. Não comprova integração da AnaClara. Produção
registrada não contém OpenAI; chave do painel não habilita a reserva.
Novo teste humano no legado repetiu preços NFCore após pergunta Essencial.
Correção candidata reutiliza catálogo antes de qualquer fornecedor no
legado e V2, com regressões e evidência de zero tentativas. CI #641 PASS:
1505 API + 96 E2E no SHA 9e3a1004; CI #642 documental também PASS.
Homologação técnica isolada executada e aprovada em 09/12: 33 migrations,
RLS, API/Web/Worker, loopback e produção preservada. Corrigidos entrypoint
ilegível devido a umask 077 e port binding ausente em rede internal,
sem abrir porta pública. Imagem candidata com camada só de permissão;
correção Dockerfile e gate CI permanentes exigem nova CI. Falta homologação
real: catálogo reconciliado, instância separada, acesso autenticado/TLS,
restrição ao destinatário e provedor de IA/orçamento. Canais e IA real
desligados no laboratório. F09 ao final.

## F10 — recuperação off-host, 09/12/2026

Ensaio real: transporte cifrado, checksums, 32 migrations e RLS aprovados.
Aceite reprovado por dados de sessions no arquivo legado; banco temporário
eliminado. Correção candidata dos caminhos ativos; CI #638 reprovada
apenas na formatação Ruff, corrigida sem alterar os testes. Nova CI pendente.
Novo backup no SHA 9e3a1004 e restauração off-host PASS em 09/12 às 13h14:
AGE, checksums, PostgreSQL 16.15, 32 migrations, sessions vazia, RLS,
leitura sem escopo bloqueada e limpeza aprovados. Preservar a evidência
privada e a cópia cifrada. Não reutilizar o arquivo legado como certificado.
Recuperação aprovada, demais gates de release ainda pendentes. Nenhuma
mudança de produção.

## Testes que só podem ser feitos com as contas

1. WhatsApp real: handshake do webhook, assinatura, mensagem recebida, resposta, status de entrega, "SAIR"; **teste da conexão** (token, número, conta) e **envio de texto e de template** (formato do corpo conferido contra a resposta real).
2. Template real: criar pela API (`POST /<WABA>/message_templates`), conferir aprovação/recusa e motivo na sincronização, categoria devolvida, variável no início/fim do texto, e envio fora da janela de 24 h com parâmetros.
3. Compra de teste Cakto e Hotmart (plataforma) e eventos de checkout (clientes que usam essas plataformas), **com a captura ligada** (`docs/OPERACAO.md`): `capture show` diz o que bateu e o que faltou, e `capture export` gera a fixture anonimizada para o repositório.
4. Gemini real: `ai-check` e uma conversa de ponta a ponta.
5. Login Google real em staging.
6. Messenger e Instagram reais: handshake, assinatura, mensagem recebida (ID de quem escreve), resposta (formato de envio e janela de 24 h), entrega/leitura e "SAIR". O formato do envio do Instagram (qual ID e qual endereço da Graph API) **não foi confirmado**.
7. Limites da Meta: camada de mensagens do número (250 → 2.000 contatos únicos por 24 h); ajustar `Limite diário do número` em Recuperação.

## Operação: o que só o ambiente real responde

Criar o primeiro administrador da plataforma no staging (`cli create-platform-admin --email ...`) e entrar com o Google de verdade;
conferir a tela de administração com clientes reais de teste; rodar o `loadtest` contra o staging **só com `--remote` e sabendo o
custo** (os números do repositório são da máquina de teste); decidir se e como a F&M quer ser avisada de incidente (hoje só `ops-check`
por cron e a tela de saúde: não há e-mail, WhatsApp nem serviço externo, ficou fora de escopo).

## Segurança: o que só o ambiente real responde

Ver o fim de `docs/SEGURANCA.md`. Resumo: conferir no staging qual IP chega à API atrás do painel (define `FM_TRUST_PROXY`), que o
proxy do Render não remove os cabeçalhos de segurança (`cli smoke` avisa), rodar o `preflight`, e contratar um teste de invasão
antes de abrir para clientes.

## Decisões de produto abertas

- Janela de atribuição de venda recuperada: decidida em 5 dias (D6, 04/10/2026).
- Carência em atraso antes de suspender (D10): **3 dias, decidido em 05/10/2026**. Carência da exclusão da conta: **30 dias, decidido em 05/10/2026**.
- Segurança (Bloco 19), decisões do Diretor: duração da sessão e expiração por inatividade (hoje 14 dias fixos); nonce na CSP do painel; contratar teste de invasão.
- Privacidade (Bloco 18), decisões do Diretor e do advogado: prazo de retenção das conversas (365 dias provisório), carência da exclusão da conta (30 dias provisório), e se o bloqueio de contato deve ser guardado só como hash com chave própria (hoje fica o telefone ou ID, sem nome nem mensagens, para não correr o risco de esquecer o bloqueio na rotação da chave).
- Limites e preços por plano (valores atuais de `plans.limits`, 1000 respostas de IA por mês, são **provisórios**; custo real por resposta só se sabe após o `ai-check`).
- Sequências e textos padrão da recuperação.
- Quando buscar Tech Provider (exige CNPJ).
- Senha do dono do banco do staging (`neondb_owner`, Neon): foi exposta em conversa privada em 06/10/2026. Trocar ("Reset password" no Neon) ao fim do staging e atualizar `FM_DATABASE_ADMIN_URL` no Render.
- Segredo do cliente OAuth do Google (staging): apareceu em captura de tela enviada em conversa privada em 07/10/2026. O login não usa esse segredo; mesmo assim, criar um novo e apagar o antigo em Google Cloud, Clientes, no projeto `AtendeVendeIA staging`.
- IA multi-provedor: hoje só existe o adaptador da Gemini, na porta `AiModel` (`ai/model.py`). Falta escolher o provedor por configuração, adaptadores da Anthropic e da OpenAI, custo medido por provedor e comparação com `ai-eval`. Fábio pediu em 06/10/2026 que isso **não** entre agora: tratar depois do staging, em bloco próprio. Antes de decidir por preço, conferir a fonte oficial de preços.
  - Preços consultados em 07/10/2026 (por 1 milhão de tokens, entrada e saída): Gemini 3.8 Flash US$ 0,75 e 3,75 (preço promocional até 31/12/2026; de 01/01/2027 sobe para US$ 1,50 e 7,50); Gemini 3.1 Flash-Lite US$ 0,25 e 1,50; Gemini 3.5 Flash-Lite US$ 0,30 e 2,50; GPT-5.6 Luna US$ 0,20 e 1,20 (preço de terceiros: a página oficial da OpenAI bloqueou a consulta; conferir antes de decidir). Estimativa por 1.000 respostas (2.000 tokens de entrada e 300 de saída, suposição): 3.8 Flash cerca de US$ 2,60; Luna cerca de US$ 0,76.
  - **Não usar o Gemini 2.5 Flash-Lite**: desligamento anunciado para 16/10/2026 na API de desenvolvedor (20/10 na Vertex), com relatos de 404 desde julho.
  - Decisão por qualidade, não só preço: o `ai-eval` mede segurança e obediência (preço ou link inventado, opt-out, passar para uma pessoa), não poder de venda. Plano: rodar o `ai-eval` em 3.8 Flash, 3.1 Flash-Lite e Luna, e uma pessoa ler conversas lado a lado. Decidir antes de 31/12/2026.

### Checkpoint sites FM — 09/12/2026

Bases reais conferidas sem escrita: FM 12, NFCore 23, Iron Fit 23,
Kordena 21, institucional 95 (14 originais AV + 81 projeções).
Reutilização em código, sem recadastro, com escopo e autoridades
existentes. Falta nova CI, configuração governada das duas credenciais
(não copiar do cadastro legado), homologação do fallback com chamadas
limitadas e dos quatro sites com sessões sintéticas, reconciliação A02
do mapping FM antes de ativar V2 Web, e WhatsApp dedicado. Não alterar
produção até os gates e autorizações. F09 independente ao final.

### Checkpoint — compatibilidade de imagem (09/12/2026)

CI #645 PASS no 5c14d407 (1509 API + 96 E2E); build Contabo
falhou antes da troca de containers, por COPY --chmod incompatível
com builder legado. API anterior ready. Ajuste para COPY + RUN
chmod 0444 e gate de imagem legado; nova CI e atualização isolada
necessárias antes da homologação real. Não instalar BuildKit nem
alterar a infraestrutura compartilhada para contornar a falha.


### CI #646 e ativação técnica isolada — 09/12/2026

SHA funcional `bdc4bc27306e4ca2378488d9904727c57b7c44a1`, árvore `9bcfea64d519226d0f7d0faf4ac940e15f4f51ad`. [CI #646](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48423171149) PASS; demais três workflows do SHA PASS. Executor remoto com checksum conferido, saída 0: HML_CERTIFIED_IMAGE_PREFLIGHT_PASS, HML_ONLY_API_WORKER_IMAGES_CHANGED_PASS, HML_API_WEB_READY_PASS, HML_FRESH_WORKER_HEARTBEAT_PASS, HML_KNOWLEDGE_SMOKE_PASS, HML_PRODUCTION_DB_WEB_UNCHANGED_PASS e HML_BDC4BC27_ACTIVATED. Ativação somente no laboratório, sem rebuild. Não repetir ativação. Próximo gate: credenciais próprias de homologação, modelos autorizados e teto de consumo explícito, privacidade e saída restrita aos provedores. Gemini primário, OpenAI reserva; homologação real e chats pendentes. WhatsApp exige transporte separado e restrição ao destinatário autorizado. Gate 0 NO-GO para release; sem merge ou promoção. Novo HEAD documental exige CI própria.

### Homologação comercial local — 10/12/2026

Quatro canais Web sintéticos na imagem bdc4bc27: FM V2, NFCore, Iron Fit,
Kordena HTTP 200, FAQ cadastrada, zero tokens; PostgreSQL e produção
preservados. Não confundir com teste dos domínios públicos. Falta
credencial própria OpenAI (diagnóstico privado preparado, uma chamada
real no máximo, ainda sem resultado), regularização/credencial Gemini,
egress e orçamento governados para ativar os dois fornecedores.
Não reutilizar chaves de produção nem capturar segredos de interfaces.
WhatsApp real exige transporte/instância dedicados e restrição ao número
de teste já autorizado; canais reais continuam desligados. F07 real,
auditoria F09 e release pendentes. Gate 0 NO-GO.

### Reserva OpenAI — diagnóstico real aprovado (10/12/2026)

Resultado sanitizado do executor privado conferido diretamente no Windows:
status PASS, árvore fonte funcional 7511248102c58f48fb47dc8bf1821a209e85b398
(candidata bdc4bc27306e4ca2378488d9904727c57b7c44a1), modelo gpt-6-luna,
uma chamada real OpenAI, HTTP 200, 3133 tokens de entrada e 176 de saída
(total 3309), uma tentativa semântica, governança aprovada, sem fallback
interno e sem erro. Gemini 503 foi simulado, com uma tentativa simulada:
o ensaio prova a troca automática para o adaptador real OpenAI e a
aceitação da proposta institucional; não prova indisponibilidade real
do Gemini nem execução da reserva pela composição Contabo em operação.
A credencial foi fornecida pelo Diretor em entrada oculta e mantida
somente na memória do processo; não foi persistida nem publicada.
Não repetir esse diagnóstico pago. Não solicitar a chave pelo chat.
CI documental #648 PASS no ef42c7472063d0d4ac42fc32433aa2d3b4f5d5d3
(https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48463557429);
quatro workflows aprovados. Imagem funcional e quatro canais Web locais
já aprovados; não reconstruir, não recadastrar dados nem repetir ensaios.
Falta regularizar/homologar Gemini, provisionar ambas as credenciais
em homologação com orçamento e egress governados, certificar o fallback
no runtime e a telemetria financeira, validar chats públicos e transporte
WhatsApp dedicado sob os controles da matriz. Nenhuma ativação de
provedor no servidor, envio, alteração de produção ou promoção neste
checkpoint. F09 ao final; Gate 0 NO-GO para release.


### Atualização P2/F01 — 10/12/2026

Gemini permanece pendente de regularização financeira, sem obrigação de
pagamento para avançar a construção. Diretor autorizou modo primário
OpenAI institucional temporário; diagnóstico OpenAI real já aprovado,
novo modo exige CI e homologação isolada, orçamento e egress governados.
Não atribuir certificação ao Gemini. Ver matriz PR4 para gates de canais,
certificação independente e autorização específica de release.

CI #650: falha apenas no lint do teste Web; correção de formatação e
32 testes direcionados/mypy aprovados no Windows. CI oficial do novo SHA,
homologação real e gates de release ainda necessários. Sem mudança no VPS.
