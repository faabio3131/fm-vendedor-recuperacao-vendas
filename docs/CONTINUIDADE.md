# Continuidade entre conversas e aparelhos

Para quem abrir uma conversa nova (por exemplo no PC) e precisar retomar de onde parou. O repositório é
**público** desde 04/10/2026 (decisão do Fábio, para liberar o GitHub Actions): chaves, senhas, tokens,
e-mail ou telefone reais, nome de cliente e endereço de ambiente real **nunca** entram no git, nem em
documento, fixture, commit ou PR. O link da conversa abaixo só abre com a conta do Fábio.

## Ciclos entre atendentes no WhatsApp — 28/12/2026

A PR #196 permanece em Draft. A [matriz de oito cenários](ANACLARA_CERTIFICATION_PR4.md#ciclos-entre-atendentes-no-whatsapp--28122026)
amplia a regressão de despedidas. Conferir a CI do novo HEAD antes de pedir
revisão e autorização de integração. A mudança ainda não está em produção.

## Despedidas no WhatsApp — 28/12/2026

Consultar a [regressão de despedidas](ANACLARA_CERTIFICATION_PR4.md#despedidas-no-whatsapp--28122026).
Correção em candidata isolada. Aguardar CI e aprovação antes de integrar ou promover.

## Retomada da Ana Clara — 19/12/2026

Estado, ordem de merges, promoção e cadastro do Kordena: ver o
[cronograma de liberação](ANACLARA_CERTIFICATION_PR4.md#cronograma-de-liberação-da-ana-clara--19122026).
Ele substitui as pendências de Ana Clara das retomadas anteriores.

## Retomada dos avisos ao suporte — 16/12/2026

A PR #187 foi promovida no GitHub, mas a inspeção ainda mostrou a versão anterior na Contabo.
A PR #188 corrige a validação da promoção e atualiza a dependência Node indicada na auditoria.
Consultar a [matriz e cronograma atualizados](ANACLARA_CERTIFICATION_PR4.md#cronograma-operacional-do-aviso-interno--16122026)
antes de autorizar merge, instalação ou deploy. Entrega real no WhatsApp continua pendente.

## Retomada do Core FM — 15/12/2026

Para a candidata de pré-vendas por segmento, confirmação de agenda e redes Iron
Fit, usar o [checkpoint da matriz](ANACLARA_CERTIFICATION_PR4.md#checkpoint-de-pré-vendas-fm--15122026).
A base efetivamente avaliada para esse bloco é `63b8c851`. Os resultados
sintéticos não medem a redação espontânea do provedor real ou certificam
release. A #178 de preço anual/link no Web legado continua uma frente separada.
Não promover, ativar agenda, mudar cadastro ou abrir vendas a partir desta nota.

## Retomada prioritária — 09/12/2026

**AnaClara institucional V1 — PR4, Gate 0 NO-GO.** Ler primeiro as regras
em [AGENTS.md](../AGENTS.md), depois a [matriz e cronograma oficial de
certificação](ANACLARA_CERTIFICATION_PR4.md). Este documento centraliza a
retomada, não replica os números de testes: conferir a matriz e os HEADs
no GitHub. O parecer independente de 08/12 aprovou as candidatas anteriores
apenas para homologação controlada; os dois commits recuperados do Work
foram publicados nas branches das PRs #172 e #32. Não reconstruir.
O próximo bloco deve seguir a ordem de fechamento dos achados registrada
na matriz, com checkpoints publicados, CI por SHA e evidência real separada.
Prioridade imediata: F06/A03 e F08. CI #634 PASS no SHA 57d8ac7d;
ver matriz para evidências. Novas jornadas V2 Gemini/OpenAI, antirrepetição
literal e diagnóstico sintético OpenAI exigem CI própria. CI #635 falhou
no Ruff E501 (linha de 101 caracteres); corrigida a formatação do teste,
sem mudar as asserções. Confirmar nova CI integral. O cadastro ai_model
não ativa a reserva institucional. Diagnóstico pago exige autorização.
CI #636 no SHA 3634f351: 1494 API + 96 E2E PASS. Prioridade atual F10:
backup cifrado recuperado fora do VPS; PostgreSQL 16.15, 32 migrations
e RLS PASS, mas sessão restaurada indevidamente. Certificação FAIL.
Correção dos dois caminhos ativos para exclusão explícita de dados de
sessions e validação do TOC publicada nesta candidata. CI #638 falhou
somente em Ruff format (lista de argumentos em test_ops.py); formatação
corrigida conforme o log. Exigir nova CI integral,
executor corrigido governado e novo ensaio real. Não reutilizar a
evidência local anterior como prova de exclusão. Ver matriz oficial.
CI #639 PASS: 1495 API + 96 E2E no SHA 6c0a3031. F10 real ainda pendente.
Novo teste real da API OpenAI (Luna HTTP 200, 216 tokens sintéticos) PASS
apenas no fornecedor; produção continua sem adaptador. O operador repetiu
“Qual o valor do essencial” no legado e recebeu NFCore. Causa: precedência
indevida do histórico; candidata anterior já corrige esse caminho.
Novo checkpoint: V2 também resolve preço exato antes de IA, com auditoria
de zero tentativas, regressão da frase real e catálogo divergente.
CI #640: 1504 PASS, 1 FAIL (consulta de auditoria do teste, coluna
created_at inexistente). Resposta e consumo aprovados antes da falha.
Corrigida correlação pela resposta exata; exigir nova CI integral.
Não atribuir ao fornecedor o erro determinístico observado.
CI #641 PASS: 1505 API + 96 E2E no SHA 9e3a1004.
Novo backup corrigido e recuperação off-host aprovada em 09/12 às 13h14
BRT: 32 migrations, sessions vazia, RLS, leitura sem escopo bloqueada,
checksums e limpeza PASS. Evidências privadas conferidas pelo Commander.
CI #642 PASS no checkpoint documental c121c5a. Homologação técnica
9e3a1004 concluída na Contabo em 09/12 pelo Commander: 33 migrations
com checksums, RLS, API/Web, heartbeat Worker, loopback e produção
preservada PASS. Corrigidos umask 077 (entrypoint 0600 ilegível ao app)
por camada de imagem apenas de permissão 0444, e ausência de publicação
de porta em rede internal por proxy systemd transitório só em loopback.
Ambiente sintético test, redes internas e canais/IA reais desligados.
Correção definitiva do Dockerfile e gate CI de imagem nesta PR; exigir
CI própria e não atribuir ao HEAD novo o ensaio operacional anterior.
Retomar F06/F07: reconciliar catálogo, acesso HTTPS/OAuth, instância
dedicada de WhatsApp, restrição ao destinatário autorizado e credenciais
de IA/orçamento. Não confundir laboratório com domínio comercial nem
liberar tráfego real sem esses controles. Depois F09 e release governado.
Por decisão do Diretor, certificação independente F09 somente ao final da
construção; não dispensa gate antes de release. Gate 0 NO-GO.

As seções de outubro abaixo são histórico da construção inicial, não instruções
para reinstalar staging ou reiniciar o produto. Em dezembro, a operação institucional
já possui serviços na Contabo, catálogo conferido em produção somente leitura e
instância Evolution confirmada em estado open; a V2 ainda não está ativada.
Backup/restauração local e remapeamento/rollback Web em cópia real isolada
já passaram; não repetir sem alteração relevante. As pendências vigentes são
as jornadas reais WhatsApp V2 (destinatário de teste autorizado, cadastro e
privacidade verificados; sete cenários internos aprovados na CI #627; revalidar
estado/pausa e ambiente isolado antes do transporte real), recuperação cifrada
off-host (recuperação aprovada em 09/12; demais gates de release pendentes),
validação do Gemini após regularização do provedor e auditoria independente
final, conforme matriz. Não ativar flags ou enviar mensagens de teste sem autorização específica.
Consultar `docs/CONTABO_PRODUCTION_PULL.md` e os procedimentos governados atuais,
não presumir que os planos antigos de Render ou Hetzner continuam vigentes.

## Acesso administrativo Contabo — procedimento de continuidade (09/12/2026)

O Diretor determinou preservar o comando de SSH utilizado em 08/12, sem
improvisar outro acesso. O comando exato e o hostname esperado estão no documento
operacional privado `ATENDEVENDEIA_ACESSO_CONTABO.md`, em
`%USERPROFILE%\Documents\FM Tecnologia\DOCS` no Windows do Diretor.
Arquivo criado e linha exata verificada pelo Desktop Commander em 09/12.
Não publicar endereço real, senha ou conteúdo de chave privada no GitHub.

- Usar Windows PowerShell/Terminal, SSH na porta 22 e identidade administrativa
  existente, com `ConnectTimeout=10`, `StrictHostKeyChecking=yes` e
  `IdentitiesOnly=yes`. Não misturar identidades de outros SaaS.
- Se aparecer `Enter passphrase for key`, o Diretor informa a passphrase da chave
  local diretamente no terminal; se aparecer solicitação de password do usuário
  root, trata-se da senha root. Nunca solicitar credenciais no chat.
- Confirmar o hostname contra o documento privado antes de qualquer operação.
  A autenticação administrativa interativa e SCP com senha root foram confirmadas em 09/12; recusa de autenticação
  não autoriza recriar chave, desabilitar verificação de host ou alterar firewall.
- F10: primeiro recuperar acesso, depois verificar destino de backup cifrado
  off-host e PostgreSQL de recuperação isolado. O Diretor informou possuir
  backup automático Contabo contratado; não restaurar sobre o VPS em produção
  para obter evidência. Sem transferir dados reais a destinos não verificados.

## Conversa de origem (cloud)

Link da sessão do Engenheiro Sênior que construiu os Blocos 1 a 10C:
<https://claude.ai/code/session_01XHjB6bTVBd61bSzPXR3v8a>

Se a conversa nova não conseguir abrir o link, ela deve ler o repositório (`AGENTS.md`, `README.md` e os
documentos listados abaixo) e continuar a partir do estado descrito aqui.

## Leia nesta ordem

1. `AGENTS.md`: regras obrigatórias (nenhum merge ou deploy sem aprovação do Fábio; nenhum segredo no git).
2. `docs/LANCAMENTO_MVP.md`: escopo, decisões D1 a D9, testes com contas reais, go/no-go.
3. `docs/PENDENCIAS_EXTERNAS.md`: contas e ações do Fábio.
4. `docs/STAGING_RENDER.md`: criar o ambiente de construção (Render grátis).
5. `docs/OPERACAO.md` e `docs/ARQUITETURA.md`.

## Estado em 04/10/2026 (tarde)

- Construídos (contra simuladores): Blocos 1 a 10C, 11 (Messenger e Instagram), 12 (ciclo de vida da assinatura),
  13 (relatórios de recuperação), 14 (captura segura de eventos reais) e 15 (prontidão de subida). O prompt mestre
  `docs/PROMPT_MESTRE_BLOCOS_11_A_15.md` está concluído; cada bloco entrou no `main` pela sua PR com o CI verde.
- Em andamento: `docs/PROMPT_MESTRE_BLOCOS_16_A_20.md` (16 primeiros passos, 17 qualidade do vendedor IA, 18 LGPD,
  19 segurança, 20 operação da plataforma). Os Blocos 16 (primeiros passos), 17 (qualidade do vendedor IA), 18 (privacidade e LGPD) 19 (segurança e limites de abuso) e 20 (operação da plataforma) estão feitos: o prompt mestre dos Blocos 16 a 20 está concluído.
- **GitHub Actions:** ficou bloqueado por cobrança da conta (04/10/2026) e foi **liberado** quando o repositório
  virou público; o CI (`api`, `web`, `e2e`) roda normalmente e é condição de qualquer merge.
- Ainda **nada** foi validado com conta real (Render, Google, Meta, Gemini, Cakto, Hotmart).
- **Render em suspenso, por decisão do Fábio:** construir primeiro, sem gastar, e subir ao servidor só no
  final para os testes. O blueprint `atendevendeia-construcao` foi criado no Render, mas o banco grátis não
  foi criado (o Render permite um banco grátis por workspace e a vaga já está ocupada por outro projeto do
  Fábio). `fm-seller-api` ficou em falha de deploy e `fm-seller-web` subiu; **os dois foram suspensos**
  (retomar com "Resume Web Service"). Não há URL pública em uso. O banco e o painel de outro projeto no mesmo
  workspace não devem ser tocados.
- Para subir de verdade, decidir o banco: pago (a partir de cerca de US$ 6/mês) ou Postgres grátis fora do
  Render (precisaria permitir criar o papel `fm_app`; não testado).
- **Fase atual (05/10/2026):** `docs/PLANO_FASE_STAGING.md`. Parte A (documentos, registro de testes, ensaio local) sem conta e sem custo; Parte B
  (staging no Render grátis e testes com contas reais) só com o "go" do Fábio, item a item. Decisão: Render grátis só para o staging; produção em
  outro provedor com região em São Paulo, escolhido depois. O plano grátis **não tem worker**: o que depende dele (vendedor IA, recuperação,
  fila de saída) não é testável ali (ver `docs/STAGING_RENDER.md`).
- **FM Command (05/10/2026):** o Fábio tem um centro de controle próprio (repositório `FM-CONTROL-CENTER`, só lido por este agente). O AtendeVendeIA expõe
  `/v1/control-plane/fmcc/*` (ADR-0004, `docs/FM_COMMAND_INTEGRACAO.md`); o conector do lado do FM Command precisa ser feito no repositório dele, com a
  autorização do Fábio. Nada conectado de verdade ainda.
- Textos jurídicos em rascunho em `docs/juridico/` (P8); faltam o advogado e o provedor em São Paulo.
- Cópia da documentação no Google Drive: pasta "AtendeVendeIA (cópia do projeto)", **só os documentos do
  repositório** (prompts mestres não vão). É um retrato; refazer quando um bloco fechar.

## Esclarecimento de escopo (04/10/2026)

O Fábio deixou claro que o SaaS tem **todas** as funções (atendimento, venda e recuperação de carrinho,
Pix e boleto). Cakto e Hotmart têm dois papéis separados:

1. **Onde vendemos o AtendeVendeIA.** Não exige código. O único código é a criação automática da conta de
   quem compra (`/v1/platform/webhooks/*`); sem ele, cria-se a conta com `create-tenant`.
2. **Fonte de dados dos clientes que vendem lá.** Os adaptadores de checkout (`events/`) recebem
   carrinho abandonado, Pix e boleto para a recuperação.

O código não deve depender de onde o SaaS é vendido. Uma tentativa de registrar "Cakto/Hotmart só como canal
de venda" (PR #15) foi um erro de leitura e foi fechada sem merge.

## Próximos passos históricos (outubro; substituídos para a AnaClara pela matriz PR4)

Agora: seguir `docs/PLANO_FASE_STAGING.md` (cada PR só entra com o CI verde). Cobrança própria e anúncios ficam fora por ora.
Testes só com simuladores até o item B1 do plano, e só com o "go" do Fábio.

Do Fábio, na subida ao servidor: escolher o banco; retomar ou recriar o ambiente no Render pelo guia
`docs/STAGING_RENDER.md`; ligar `atendevendeia.com.br` (já registrado) à landing; criar o Client ID do Google; colar a documentação
ou um evento de exemplo da Hotmart (a página oficial deu 403 e não foi contornada). Depois, com as contas:
testes reais da seção 4 de `docs/LANCAMENTO_MVP.md`.

## Combinados de trabalho

- O Fábio decide; o Engenheiro Sênior analisa, propõe, executa e documenta.
- Nunca declarar sucesso sem verificação; marcar como "não confirmado" o que não foi visto com conta real.
- Cada PR só entra no `main` com o CI verde e com a aprovação do Fábio (nos prompts mestres, a autorização dele
  para o merge está escrita no próprio prompt).

### Checkpoint — conhecimentos e canais FM (09/12/2026)

READ ONLY Contabo: FM 12/6, NFCore 23/4, Iron Fit 23/8, Kordena 21/2
(conhecimentos/ofertas); institucional 95/11, 81 projeções e 14 originais
AV. Todos ativos. Gemini configurado, reserva OpenAI e V2 desligadas.
Não reconstruir ou importar cegamente: as bases estão preservadas.
Correção de correspondência exata, projeção AV e reserva para sites
oficiais (mapa e origem específicos, opt-in). Preservar demais tenants,
schema, histórico e contratos. CI #643: 1504 PASS/1 falha da asserção
Dockerfile; ajuste para COPY --chmod=0444 e regressões direcionadas.
Nova CI e homologação dos sites/WhatsApp ainda necessárias; usar planner
A02 existente para mapping FM, com aprovação. Sem merge/deploy.

### Checkpoint — build Contabo (09/12/2026)

CI #645 PASS, 1509 API + 96 E2E no 5c14d407. Atualização técnica
isolada interrompida antes da troca da API/Worker: builder legado
não suporta COPY --chmod. API anterior continuou ready. Corrigido
COPY + RUN chmod 0444 e gate de imagem com DOCKER_BUILDKIT=0,
sem alterar lógica comercial, usuários, dependências ou schema.
Exigir nova CI, reutilizar banco/Web e imagens de rollback do
laboratório. Em seguida, configuração governada e homologação
real da contingência e dos canais. Sem promoção de produção.


### CI #646 e ativação técnica isolada — 09/12/2026

SHA funcional `bdc4bc27306e4ca2378488d9904727c57b7c44a1`, árvore `9bcfea64d519226d0f7d0faf4ac940e15f4f51ad`. [CI #646](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48423171149) PASS; demais três workflows do SHA PASS. Executor remoto com checksum conferido, saída 0: HML_CERTIFIED_IMAGE_PREFLIGHT_PASS, HML_ONLY_API_WORKER_IMAGES_CHANGED_PASS, HML_API_WEB_READY_PASS, HML_FRESH_WORKER_HEARTBEAT_PASS, HML_KNOWLEDGE_SMOKE_PASS, HML_PRODUCTION_DB_WEB_UNCHANGED_PASS e HML_BDC4BC27_ACTIVATED. Ativação somente no laboratório, sem rebuild. Não repetir ativação. Próximo gate: credenciais próprias de homologação, modelos autorizados e teto de consumo explícito, privacidade e saída restrita aos provedores. Gemini primário, OpenAI reserva; homologação real e chats pendentes. WhatsApp exige transporte separado e restrição ao destinatário autorizado. Gate 0 NO-GO para release; sem merge ou promoção. Novo HEAD documental exige CI própria.

### Homologação comercial local — 10/12/2026

CI #646 funcional bdc4bc27 e CI #647 documental c66bd4aa PASS.
Imagem certificada já ativa, não reconstruir. Quatro sites no laboratório
com tenants e FAQs exclusivamente sintéticos: FM V2, NFCore, Iron Fit e
Kordena HTTP 200, respostas cadastradas, zero chamadas/tokens; produção,
Web, banco e redes internas preservados. Overlay privado de Web aplicado.
Ver evidência e critérios na matriz PR4. Não executar novamente seed/overlay
sem reconciliar o estado atual. Teste real da reserva OpenAI preparado em
terminal privado (entrada oculta, uma chamada, modelo gpt-6-luna,
1024 tokens de saída, Gemini 503 simulado, sem dados reais); aguarda
credencial, resultado ainda não comprovado. Gemini pendente de
regularização; não habilitar fallback real sem as duas credenciais,
egress e orçamento. Evolution/WhatsApp desligados: exigir instância
dedicada e destinatário anteriormente autorizado. Sem merge/deploy.
Novo checkpoint documental exige CI própria.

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


### Retomada prioritária — OpenAI temporária (10/12/2026)

CI #649 e quatro workflows PASS no SHA feca4ed1. Diretor autorizou
OpenAI primária temporária sem Gemini por restrição financeira.
Ver matriz PR4 para o novo opt-in exclusivo FM_AI_OPENAI_PRIMARY_ENABLED,
configuração, escopo e pendências. Nova CI obrigatória antes da troca
isolada de API/Worker. Preservar Web, banco e homologação local dos quatro
sites, não repetir diagnóstico pago. Gemini real pendente; certificar
contingência OpenAI, canais e F09. Gate 0 NO-GO, sem merge ou produção.

### Checkpoint CI #650 — 10/12/2026

CI #650 no SHA 0dcd7c9 falhou exclusivamente no lint E501 do teste Web.
Demais três workflows PASS. Formatação corrigida; Ruff local (226 arquivos),
32 testes OpenAI/configuração e mypy (138 fontes) PASS. Ver matriz PR4.
Nova CI obrigatória antes de ativar o modo OpenAI institucional no laboratório.

### Chave de IA do painel para a AnaClara (10/12/2026)

Decisão do Diretor: a AnaClara da FM (cognição v2 no WhatsApp) usa a chave da OpenAI
salva no painel em "Modelo de IA próprio" (`connections.provider='ai_model'`), sem
variável no servidor. Ordem: chave do painel primeiro, modelo da plataforma como reserva
em falha de provedor. Modelo padrão `gpt-6-luna` (campo opcional "Modelo" no painel).
"Testar conexão" desse item faz uma chamada real mínima à OpenAI; só marca "conectada" com
HTTP 200 e resposta válida. Falha de provedor gera mensagem honesta de instabilidade
(na segunda vez oferece atendimento humano) em vez da pergunta genérica. Escopo do teste:
sintético (MockTransport); chamada real em produção ainda não comprovada.

### Bateria real de 10/12 e correções da PR #177 (10/12/2026)

Produção `f1b1c3f`: o Diretor testou 15 perguntas no WhatsApp da FM (real). A IA
responde com a chave do painel. Falhas: receita de bolo respondida, Pix caindo na
contingência, respostas longas com ressalvas, 280 alunos sem indicação de plano,
silêncio nas perguntas 13 a 15 (limite de 10 respostas/hora com adiamento mudo) e
áudio sem resposta (transcrição depende do Gemini, sem crédito). Decisão do Diretor:
juntar as correções e fazer uma única promoção, só após testes e aprovação.
Correções na PR #177 (detalhes na matriz PR4). Próxima ação: CI verde, aprovação do
Diretor, merge, promoção e repetição da bateria real.
