# AnaClara — PR 4/4: certificação operacional governada

Base: `bee4687f893f583ba53756cbfcc2470245a05e69`, árvore `5d34d1d952227b373704f6561408c0167bd0c458`.
PR #171 integrada; CI pós-merge 47949221563, 1422 API + 96 E2E.
Gate 0 permanece NO-GO. Este bloco não altera configurações, flags, cadastro, produção,
migrations ou o transporte real.

## Checkpoint de pré-vendas FM — 15/12/2026

Candidata separada a partir de `63b8c8514023cf36e9b90090885fe999bf282b96`, sem
interferir na #178 ou no outro repositório do AtendeVendeIA. A bateria local em
PostgreSQL e transporte simulados encontrou resposta inicial sem produto para
estética, promessa de agenda sem execução e indicação de plano de unidade para
rede. O novo bloco preserva:

- Apresentação do AtendeVendeIA com exemplo e uma pergunta por negócio em descoberta
  de estética, salão e barbearia. A recomendação não afirma que a agenda está
  integrada. Exemplos distinguem barbearia de clínica e oficina de lava-rápido;
  resposta usa necessidades mantidas quando o cliente rejeita só a agenda. Na
  triagem, diferenciar loja pet, alimentação, serviços e lacunas de transporte
  ou gestão jurídica sem prometer solução fora do portfólio.
- Texto institucional e conhecimento cadastrado não podem afirmar reserva,
  confirmação, remarcação ou cancelamento fictícios. O Core FM não tem recibo de
  agenda; palavras do modelo nunca criam a ação. Se a proposta for barrada,
  orientar sobre pedidos de horário sem declarar reserva. Nenhum canal real
  foi usado neste checkpoint.
- Rede ou múltiplas unidades do Iron Fit Core vai para avaliação humana, sem
  preço de unidade ou link automático. A seleção de planos para uma unidade e
  preços por período continuam lendo o catálogo autorizado. Verificar a pergunta
  seguinte de link no mesmo contexto, não apenas a resposta inicial.

Aceite interno: executar a bateria nos dois caminhos e as regressões dos canais
com PostgreSQL local, Ruff e mypy strict. Aprovação, CI de PR, confirmação do SHA
em execução e homologação com contato autorizado são etapas separadas. **Gate 0
continua NO-GO para release.**

## Estado vigente e cronograma de fechamento — 10/12/2026

**Gate 0: NO-GO.** Não há autorização de merge, migrations, alteração de configuração
ou deploy. Candidatas em Draft. Não confundir teste sintético com certificação real.
Este bloco é a referência de continuidade; os registros seguintes são históricos.

### Baseline auditada e checkpoints recuperados

| Candidata | SHA auditado pelo Gemini (00h35 BRT) | Checkpoint de código recuperado do Work | Árvore do checkpoint |
| --- | --- | --- | --- |
| [Backend #172](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/pull/172) | `debca88a8deb7b1ae9c4da9b18965cb3e2c8d130` | `f7288ed7a0387c5fc74283ffd7fecb67bff796f3` | `bd433bd8543040dd913be04f815acd35b8446ab1` |
| [Widget #32](https://github.com/faabio3131/fm-site-novo/pull/32) | `e2a740ff0701c1c594dbe3d2f84f0da551242916` | `0133a8fdcd45c0212bb0099e030b511b28fd350f` | `333973d1725abff920b6a81abb88b9689ae4c174` |

Parecer independente de 08/12/2026: **aprovado exclusivamente para staging/homologação
controlada nos SHAs auditados**, 0 críticos, 3 altos, 1 médio e 1 baixo. Evidências
privadas permanecem no pacote original; não publicar links privados neste repositório.
Os commits recuperados foram publicados por fast-forward e confirmados no GitHub.
Não há certificação independente desses novos commits ainda. Este próprio ajuste de
documentação gera novo HEAD, não altera a identidade dos checkpoints de código acima
nem substitui a CI e reauditoria do HEAD efetivo.

| Evidência | Resultado verificado | Escopo |
| --- | --- | --- |
| [CI baseline backend](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/47976977550) | 1428 API + 96 E2E, 1 aviso | SHA debca88, histórica |
| [CI baseline widget](https://github.com/faabio3131/fm-site-novo/actions/runs/47976978948) | 32 PASS | SHA e2a740f, histórica |
| [CI #614 backend](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48083268262) | 1429 API PASS sem avisos, mypy PASS, Web PASS; E2E: em execução na verificação; não reutilizar os 96 PASS da candidata anterior | SHA f7288ed, nova |
| [Auditoria dependências #23](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48083268533) | Python e Node PASS | SHA f7288ed |
| [CI widget](https://github.com/faabio3131/fm-site-novo/actions/runs/48083358010) | 32 unitários + 1 Chromium PASS | SHA 0133a8f; evento de visibilidade simulado em navegador real |

Reconciliação anterior, produção somente leitura: 81/81 FAQs projetadas, 95 conhecimentos
ativos, 11/11 ofertas e valores-base dos 11 checkouts Cakto conferidos; 14 conversas do
tenant Web legado preservadas. NFCore/Kordena apenas informativos; AtendeVendeIA e Iron
Fit Core têm checkout governado. A prévia divergência da FAQ fiscal foi resolvida sem
sobrescrever cadastro. Evolution confirmou a instância canônica em estado open; nenhum
envio real foi executado. No Gemini, a reserva passou no teste de desconto indevido,
mas ambos os modelos retornaram 503 na jornada de preços. Fallback seguro não inventou
valores. Reserva usada somente no ensaio, não configurada em produção.

### Incidente de continuidade comercial — 09/12/2026

Teste real legado confirmou novo ciclo repetitivo em qualificação de escritório
jurídico: cliente selecionou duas frentes; o motor persistia três opções e
rejeitava a cardinalidade. Frase referencial mais longa também não era
reconhecida. Mesmo blob de commercial_authority.py e0847f4 na production
d3a892d e no checkpoint 89dacd2. Não constitui verificação de SHA do host.

Correção candidata: duas frentes explícitas na pergunta jurídica; preservar a
ordem das três opções históricas e requalificar a ambiguidade uma vez;
reconhecer quantificadores vinculados à resposta entregue, pedir números
quando houver cardinalidade incompatível e impedir inferência do modelo
sem vínculo. Separar atendimento disponível condicionado, CRM/agenda
com evidência interna e controle processual não confirmado. Testes
sintéticos unitários e de worker/PostgreSQL adicionados; CI própria pendente.
Nenhuma transferência ou checkout automático, ativação V2 ou deploy.
A lógica V2 tem fluxo distinto e requer avaliação própria. Gate 0 NO-GO.

### Reserva de IA — decisão do Diretor em 09/12/2026

Por decisão expressa de simplificação, reutilizar a porta e o fallback existentes:
Gemini primeiro; OpenAI/GPT segundo para texto institucional, legado e V2;
contingência interna ao falhar. Sem novo serviço, novo Core ou mudança de
autoridade. Preservar demais tenants e áudio. Reserva opt-in, desligada por
padrão; credenciais separadas, modelo explícito, timeout e uma requisição por
tentativa, sem retry adicional na OpenAI. Rejeição de contrato não é motivo para
contornar a governança. API e worker recebem configuração; nenhum uso pago,
ativação ou deploy. A integração real e a avaliação de privacidade e orçamento
ficam pendentes antes da habilitação. Modelo final não selecionado.
Variáveis: FM_AI_OPENAI_FALLBACK_ENABLED, FM_AI_OPENAI_API_KEY,
FM_AI_OPENAI_MODEL e FM_AI_OPENAI_TIMEOUT_SECONDS.
CI #632 falhou no Ruff format de commercial_authority.py; formatação corrigida
neste checkpoint. Novos testes simulados de ambos os provedores; exigir CI
integral do novo SHA antes de avançar. Gate 0 continua NO-GO.

### Checkpoint de segurança da reserva OpenAI — 09/12/2026

CI #633 (48225836215, SHA b99f1f32d1cb6da6bb9201983663b23c96507753):
Ruff, mypy, Web, auditoria de dependências e isolamento NPM PASS;
Pytest 1485 PASS, 1 FAIL; E2E não executado. A allowlist exata de módulos
de rede detectou o novo adaptador ai/openai.py. Revisão do adaptador:
destino HTTPS fixo api.openai.com/v1/chat/completions, sem redirects,
sem proxy de ambiente, sem URL configurável por tenant, chave apenas
no cabeçalho, ativação opt-in. Atualizada somente a entrada explícita
da allowlist; acrescentadas regressões de redirect e destino fixo.
Não alterar o detector nem remover as outras exigências de segurança.
Nova CI obrigatória; nenhuma certificação real ou deploy.

O cadastro legado de Modelo de IA próprio (ai_model / ai.custom_key)
continua separado da configuração FM_AI_OPENAI_* do provedor institucional.
Salvar a chave nesse cadastro não habilita o fallback nem comprova a
conexão. O testador de produção permanece honestamente não disponível
para esse cadastro; não marcar conexão como confirmada sem integração real.
Não copiar credenciais entre autoridades, nem registrar valores ou
identificadores privados. Gate 0 NO-GO.

### Fechamento interno antes da auditoria independente — 09/12/2026

Decisão do Diretor: concluir construção e CI internas antes de uma única
certificação independente final. CI #634 do SHA
`57d8ac7db10682e738ec5970af6babff77234131` (árvore `fb1d3e321d1021fcddee00d9d0938e45a09c497f`):
[1488 API + 96 E2E PASS](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48226890224),
[auditoria de dependências PASS](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48226890189),
[isolamento NPM PASS](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48226890159).
Widget #32 HEAD d6c14605d19b3e1ff7811c59ce3d3e7e8b737993, CI 48084587801 PASS,
sem alteração neste bloco. Não atribuir essa CI ao novo HEAD.

F06/F01: acrescentadas jornadas integradas V2 (webhook Evolution autenticado,
worker, PostgreSQL, outbox, recibo e inbox) com adaptadores HTTP simulados:
NFCore seguido de preço Essencial com proposta incorreta e correção; escritório
jurídico e referência às duas frentes com rejeição da repetição literal e
avanço consultivo; dupla indisponibilidade e preço verificado sem checkout.
Guardas, isolamento, cobrança por resposta e tokens reportados preservados.
Novo diagnóstico `python -m fm_seller.cli ai-check --provider openai --real`:
dados sintéticos, sem banco, sem WhatsApp, até duas tentativas semânticas,
resultado sem texto bruto ou credencial. Exige chave/modelo explícitos e
autorização de chamada paga; nunca executado em test. Não habilita reserva.
Não executar diagnóstico real, alterar configuração ou ativar V2 nesta etapa.
Testes novos aguardam CI própria; testes simulados não provam qualidade real.
F10 possui backup/restore offsite construídos, ainda exige ensaio off-host real.
F09 permanece último antes do release; Gate 0 NO-GO.

### Checkpoint CI #635 — 09/12/2026

CI [#635](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48231548681)
no SHA d5f77e777814e5813854d119cc9c64fed5f1a4f6: Web PASS; Ruff E501
em tests/test_fm_whatsapp_journeys.py:144 (101/100 caracteres).
Mypy, Pytest e E2E não executados. Auditoria #44 (48231548658) e
isolamento NPM #46 (48231548715) PASS. Corrigida exclusivamente a
formatação da seleção do adaptador no teste, com if/else equivalente;
nenhuma asserção removida ou alterada. Nova CI integral obrigatória.
Gate 0 NO-GO; sem merge, deploy ou chamadas reais.

### F10 — falha de exclusão de sessões descoberta em restauração off-host real (09/12/2026)

CI #636 no SHA 3634f351: 1494 API + 96 E2E PASS, auditoria e NPM PASS.
O ensaio off-host autorizado reutilizou o dump protegido previamente verificado
de 08/12. Cifra AGE na origem, transferência autenticada, manifesto e digest
cifrado conferidos, digest do fluxo decifrado igual ao original. PostgreSQL
16.15 separado no Windows, 32 migrations (última 0032_clean_contact_names.sql)
e RLS forçada PASS. A restauração física ocorreu; o aceite falhou porque
sessions não estava vazia. Ambiente temporário encerrado e removido.
A evidência local anterior não prova exclusão de sessões e não pode ser
reutilizada como certificação F10. A cópia cifrada permanece protegida e
não deve ser usada como candidata de release; nenhum dado de sessão,
credencial ou caminho privado foi publicado.

Causa de engenharia: FORCE RLS não restringe papéis superuser/BYPASSRLS.
Confiar apenas nas políticas para excluir sessões do dump é insuficiente.
Correção candidata nos dois caminhos ativos: pg_dump com
--exclude-table-data=public.sessions; rejeição de entrada TABLE DATA para
sessions no TOC antes da restauração, inclusive ao reutilizar marcador
antigo do executor; verificação de tabela restaurada vazia. Regressões
com sessão sintética existente e arquivo legado rejeitado antes de
mutação; ensaio offsite cifrado e testes do executor estendidos.
Nova CI exigida. Instalação governada do executor corrigido e novo
backup/restore real ainda pendentes; nenhuma mudança no banco ou
serviços de produção, nem revogação de sessões, foi efetuada.
F10 e Gate 0 permanecem NO-GO.

### Checkpoint CI #638 — 09/12/2026

CI [#638](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48302170290)
no SHA 692d0f79c533cb0dca5ddf6658a24f11d69a8787:
Ruff check PASS; Ruff format FAIL exclusivamente em tests/test_ops.py:421,
lista de argumentos de pg_dump. Web, dependências, isolamento NPM e contrato
do executor Contabo PASS; operação release corretamente ignorada.
Mypy, Pytest e E2E não executados. Aplicada a formatação exata indicada no
log do Ruff 0.17.6; nenhuma asserção, argumento ou política alterados.
Exigir nova CI integral. F10 e Gate 0 NO-GO; sem instalação, backup novo ou deploy.

### F06 — interpretação local de preço antes dos provedores — 09/12/2026

CI #639 ([run 48302898675](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48302898675)),
SHA 6c0a3031ced31a8b591baad2abac317d0d3c88a0: 1495 API + 96 E2E PASS;
dependências, isolamento NPM e contrato Contabo PASS. Release ignorado.
Ensaio real direto OpenAI em 09/12 09h39 BRT: GPT-6 Luna, HTTP 200, uma
chamada sintética, 173 tokens de entrada e 43 de saída; produto e intenção
corretos, sem preço inventado, contrato válido. Não certifica o adaptador
em execução, fallback ou WhatsApp. Chave não registrada no Git.

Novo teste humano 09h45–09h46 BRT: após pergunta NFCore, a pergunta
“Qual o valor do essencial” recebeu novamente a tabela NFCore no legado.
O código de production d3a892d107e1cbd1a70963c9a46e674a8ffd7866
não contém OpenAI e seleciona conhecimento pelo histórico sem resolver
nome do plano. O texto observado coincide com a resposta determinística
de portfolio_reply antes da chamada externa. Não há evidência de logs
correlacionados ao turno; não afirmar qual modelo foi chamado em execução.
O cadastro ai_model do painel não habilita o adaptador institucional.

A candidata anterior já corrige o legado para preço exato; a V2, porém,
consultava o modelo antes de usar o catálogo. Reutilizada a resolução
determinística existente na operação V2, antes de qualquer inferência.
Perguntas exatas e variações simples de preço dos três planos AV usam
catálogo reconciliado, sem tokens, sem checkout implícito e sem alterar
os limites do tenant, privacidade ou transporte. Divergência de catálogo
gera esclarecimento local sem preço. Legado e V2 registram fonte e
zero tentativas na auditoria. Cenários de consentimento continuam a usar
pedido de detalhes, distinto da cotação isolada; mantidas suas asserções
de entrega, autorização e isolamento. Testes de governança de propostas
incorretas e falha de fornecedores preservados. Ensaio integrado cobre
NFCore seguido da frase real, troca de foco e preço local mesmo após
ambos provedores indisponíveis. Nova CI exigida.

Sem merge, mudança de flags ou deploy. F10 real e F06 real ainda
pendentes; F09 somente ao final. Gate 0 NO-GO.

### Checkpoint CI #640 — 09/12/2026

CI [#640](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48307272138)
no SHA 2bde9cdc39d4c6e2a9c321ef6e466f38d6e9af91: 1504 testes API
aprovados e 1 falha. Antes da falha, o cenário reserve_price confirmou
preço correto, troca de foco, ausência de checkout e nenhuma chamada
adicional ao provedor. Falha exclusiva na consulta de auditoria do teste:
coluna created_at inexistente. Corrigida a consulta para correlacionar
tenant e response_id exato, mantendo a asserção catalogue/0.
Ruff/mypy, Web, dependências, NPM e contrato Contabo PASS; E2E ignorado.
Nova CI integral exigida. F10 real pendente, F09 ao final, Gate 0 NO-GO.

### Checkpoint CI #641 e recuperação F10 — 09/12/2026

CI [#641](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48333433286)
no SHA `9e3a10040993520bc808e518cb926762f907d2e6`, árvore
`efaf5c97188a24b9f5a8b2c8402c11556dae065c`: 1505 API + 96 E2E PASS;
dependências, NPM e contrato Contabo PASS. Release ignorado. O teste
integrado de preço local e auditoria pela resposta exata passou.

F10, 09/12 às 13h14 BRT: operador executou o backup-only com o executor
do SHA acima, sem deploy, na Contabo. Novo dump de 428116 bytes e arquivo
AGE de 428412 bytes. TOC sem TABLE DATA public sessions, restauração local
e RLS PASS. Cópia cifrada transferida via SCP com host key verificada.
O Commander conferiu os dois relatórios finais no Windows: PASS,
PostgreSQL 16.15 em cluster separado, hashes da cifra e do fluxo decifrado
iguais ao manifesto, 32 migrations (0032_clean_contact_names.sql),
sessions vazia, RLS forçada e leitura não escopada de mensagens bloqueada;
cluster temporário eliminado, cópia cifrada e identidade de recuperação
retidas em diretório privado. Zero chamadas de IA. Não houve alteração
do banco ou serviço de produção. Os hashes completos e caminhos privados
permanecem na evidência operacional local, não no Git. A prova de
recuperação off-host está aprovada; cofre independente, automação
recorrente e controles de release não devem ser presumidos certificados.

O Diretor corrigiu a sequência: a versão corrigida precisa estar em
execução antes do WhatsApp real. Autorizou publicação controlada para
homologação, não a promoção definitiva. A PR permanece Draft; a branch
production ainda aponta para d3a892d107e1cbd1a70963c9a46e674a8ffd7866
na verificação anterior. Não confundir aprovação de CI com instalação.

Ordem atual: (1) provisionar a candidata imutável 9e3a1004 em ambiente
Contabo separado; (2) conferir API, Web, Worker, banco, identidade do SHA
e ausência de impacto em produção; (3) configurar homologação real com
OAuth/TLS e canal/instância próprios, restrição efetiva ao destinatário
já autorizado e orçamento de IA limitado; (4) executar F06 e conciliar
F07; corrigir falhas e recertificar o código; (5) F09 independente final;
(6) merge/promoção e release definitivos pelos gates oficiais.
Preparado no Windows um executor operacional com diretório, projeto
Compose, tags, rede interna, banco e credenciais sintéticas separados;
Web apenas em loopback, modo test inicial, canais externos e provedores
desligados, V2 só no tenant sintético. Verificações de SHA/árvore, backup,
lock, recursos, RLS, migrations, health e heartbeat. Sintaxe do wrapper
e shell interno validada. Ainda depende da execução no terminal Linux
autenticado e da comprovação do resultado. Não é homologação WhatsApp
nem configuração real OpenAI. Sem instância dedicada verificada, não
redirecionar webhook, reaproveitar sessão ativa ou liberar V2 global.
Gate 0 NO-GO até o fechamento dos critérios restantes.

### Homologação técnica Contabo — 09/12/2026

CI [#642](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48349509565)
do checkpoint documental c121c5a0dff6bb812fc435223d99f7df3e5f627f:
PASS; demais workflows do SHA também PASS. A execução de homologação
usa o código funcional 9e3a10040993520bc808e518cb926762f907d2e6,
não o novo HEAD documental.

Composição independente construída, PostgreSQL e bootstrap aprovados.
As primeiras retomadas falharam por árvore esperada incompleta, expectativa
de 32 migrations (baseline do backup anterior, não da candidata) e leitura
da configuração Compose. Corrigidas sem desabilitar gates: SHA/árvore,
33 migrations até 0033_fm_turn_response.sql e checksums individuais,
papel sem BYPASSRLS e invariantes RLS PASS. Configuração validada em memória
com timeout e sem imprimir credenciais.

A etapa health revelou duas causas distintas: API encerrada com código 2
porque o umask 077 no checkout deixou start-api.sh em modo 0600,
inacessível ao usuário app UID 10001; Web respondeu HTTP 200 na rede
interna, mas Docker não efetivou o port binding em rede exclusivamente
internal. Evidências confirmadas no servidor via Commander. Reparação
operacional verificada: camada derivada da imagem candidata altera somente
a permissão do script para 0444, preserva seu SHA-256 e o usuário não-root,
não modifica código, dependências, banco ou Worker. Compose override muda
apenas a imagem da API. Redes continuam internas; proxy de socket
transitório systemd exclusivamente em 127.0.0.1:18300, sem exposição pública.
API/Web, heartbeat Worker, loopback e identidade/saúde dos containers
de produção antes/depois PASS. Marcador HML_PUBLICACAO_TECNICA_PRONTA
confirmado no terminal pelo Commander. Ambiente test sintético, sem
credenciais reais de IA, envio ou canais ativos; não é homologação real
nem publicação no domínio comercial. Proxy transitório precisa ser
revalidado após reboot ou mudança de IP da Web.

Correção permanente nesta PR: COPY --chmod=0444 do entrypoint no Dockerfile
e gate CI de build e leitura não-root com origem 0600. Nova CI exigida.
Não atribuir ao novo SHA a evidência operacional do 9e3a1004 reparado.
Próximo: reconciliar catálogo e configurar instância de homologação
WhatsApp dedicada e acesso autenticado/TLS; validar provedor real,
orçamento e destinatário autorizado antes de habilitar transporte.
Sem merge, promoção, modificação de produção ou envio real.
Gate 0 NO-GO para release definitivo; F09 somente ao final.

### Recuperação da inteligência nos sites — 09/12/2026

Consulta READ ONLY na Contabo pelo Commander confirmou production
d3a892d1: quatro sites ativos, slugs fm, nfcore, ironfit, kordena, cada um
com identidade/tenant próprio. Conhecimentos ativos/ofertas ativas:
FM 12/6, NFCore 23/4, Iron Fit 23/8, Kordena 21/2, institucional
95/11 (81 projeções: FM 12, Iron Fit 23, NFCore 24, Kordena 22;
14 originais AV). Planos e IA habilitados nos cinco tenants.
Gemini configurado, reserva OpenAI ausente/desligada, V2 desligada.
Não foram excluídos conhecimentos. Não copiar credenciais nem mover dados.

Ensaio somente leitura contra o matcher da production: as perguntas
originais "O que e o NFCore?" e "O que e a Kordena?" não eram resolvidas
mesmo estando cadastradas; exigência de duas palavras de conteúdo.
A V2 descartava as 14 perguntas originais AV por falta de prefixo.
O limite legado de 40 não explica as falhas dessas quatro bases menores.
Correção: correspondência exata normalizada e inequívoca de FAQ
informativa, sem valores/links livres; reutilização dos 14 títulos
originais revisados AV com respostas do banco (não duplicar as respostas);
novas projeções explicitamente rotuladas, desconhecidos excluídos.
V2 reaproveita a autoridade comercial e o outbox/auditoria existentes;
FAQ reconhecida não consome chamada externa. Preços/checkout continuam
nos renderizadores e validações próprios. Fallback Gemini → OpenAI
estendido aos quatro sites oficiais somente quando opt-in ativo, mapa
único autorizado e origem específica cadastrada; demais tenants e
áudio preservados. Não altera widget/API pública, RLS ou schema.
Preservar o mapeamento dos sites de produto. A reconciliação do slug fm
para V2 deve usar o planner A02 existente, revisão e autorização
específica; não mover histórico nem reconfigurar produção nesta etapa.

CI #643 (48411333124, 88472a9a): 1504 API PASS, uma asserção antiga
de COPY start-api.sh falhou após a normalização de permissões; E2E
não executado. Web, auditoria, NPM PASS. Corrigida a asserção para
exigir COPY --chmod=0444, sem retirar o ensaio real não-root.
Novos testes direcionados: FAQ curta e ambiguidade, projeção AV,
quatro sites com dados separados e reserva por escopo. CI própria
obrigatória; nenhuma chamada paga, merge, deploy ou alteração de dados
real nesta execução. Homologação de provedores, sites e WhatsApp
ainda pendente. Gate 0 NO-GO.

### CI #645 e compatibilidade do build Contabo — 09/12/2026

CI [#645](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48419919215)
PASS no SHA 5c14d4071b741760433f68ef5230260c20a4b829,
árvore 8fa3b91c147a0e31afea634db2f7b9500bc6b692: 1509 API/PostgreSQL
+ 96 E2E, Ruff/mypy/Web, auditoria de dependências #54 e contratos
Contabo/NPM #56 e release governado #113 PASS (sem publicação).
Atualização isolada: identidade do código e igualdade das árvores
de Web, migrations, pyproject e script de entrada PASS. Build da API
FAIL, antes de substituir containers: builder legado do Docker da
Contabo não suporta COPY --chmod, que funcionou na CI com BuildKit.
API anterior de homologação continuou respondendo ready.
Correção definitiva: COPY padrão + RUN chmod 0444 /app/start-api.sh
antes de pip install e USER app; mesmo conteúdo e modo 0444, sem
elevação do usuário efetivo. Ajustar asserção e executar o gate já
existente com DOCKER_BUILDKIT=0, reproduzindo o builder da Contabo.
Não instalar/atualizar Docker, não alterar dependências, aplicação,
migrations ou canais. Nova CI obrigatória para o SHA corrigido
antes de trocar API/Worker no laboratório. Preservar imagens
anteriores, Web, banco e produção. Gate 0 NO-GO.

### Ordem de execução e matriz de aceite

| Etapa | Situação | Critério de fechamento e próxima ação |
| --- | --- | --- |
| F01 / A01 — Provedores reais | OPENAI DIAGNÓSTICO PASS; MODO PRIMÁRIO CANDIDATO; GEMINI PENDENTE | OpenAI: HTTP 200, 3133/176 tokens, governança PASS; Gemini 503 simulado. Diretor optou por OpenAI temporária sem Gemini devido ao pré-pagamento indisponível. CI nova e ativação em homologação, orçamento/egress e contingência no runtime pendentes. Gemini real permanece não certificado. |
| F02 — Catálogo | EVIDÊNCIA REAL READ-ONLY CONFERIDA | Preservar digest, 81/81 FAQs, 11/11 ofertas e fontes verificadas; revalidar se dados/código mudarem. Não comprar nem importar automaticamente. |
| F03 / A02 — Mapeamento Web | BACKUP REAL E QUATRO CANAIS LOCAIS PASS | Ensaio de 08/12 preservou histórico, RLS, remapeamento FM-only, retry e rollback. Em 10/12: mapa sintético local de quatro tenants; FM V2 e três sites legado HTTP 200, resposta cadastrada, zero tokens. Domínios públicos e provedores reais pendentes; produção intacta. |
| F04 / A05 — Widget | CORREÇÃO CI PASS | Teste Chromium de perda de visibilidade entre frames aprovado no checkpoint 0133a8f; não alegar cobertura mobile/Safari real. Revalidar no HEAD final, registrar limitações. |
| F05 — Evolution | CONEXÃO REAL OPEN E HISTÓRICO CONFIRMADOS | Evidência agregada de recebimento/entrega/leitura na versão legada; F06 exige jornadas V2 controladas e classificação de falhas históricas. |
| F06 / A03 — WhatsApp | HOMOLOGAÇÃO TÉCNICA E WEB LOCAL PASS; WHATSAPP REAL PENDENTE | SHA funcional bdc4bc27 e quatro sites sintéticos locais PASS. Evolution/WhatsApp permanecem desligados. Exigir instância e credenciais separadas, TLS, restrição ao destinatário já autorizado, catálogo e telemetria antes do envio real. |
| F07 / A04 — Telemetria e segurança | CI INTERNA PASS; MEDIÇÃO OPENAI REAL PASS PARCIAL | Diagnóstico privado mediu 3133 tokens de entrada e 176 de saída. Falta conciliar faturamento e registros no runtime real; não inferir custo monetário nem atribuir uso ao banco do SaaS. |
| F08 — CI cumulativa | CI #646 FUNCIONAL E #647/#648 DOCUMENTAIS PASS | 1509 API + 96 E2E no bdc4bc27, build legado e ativação Contabo PASS; #647 c66bd4aa e #648 ef42c747 documentais PASS, quatro gates. Novo checkpoint de evidências exige CI própria, sem reconstruir a imagem funcional. |
| F09 — Auditoria final | POSTERGADA PARA O FECHAMENTO, POR DECISÃO DO DIRETOR | Após todos os blocos internos e evidências exigidas, atualizar pacote pelos deltas, manifesto e parecer vinculado aos SHAs finais; fechar achados antes do release. |
| F10 — Lançamento | RECUPERAÇÃO OFF-HOST E HOMOLOGAÇÃO TÉCNICA PASS; RELEASE PENDENTE | Backup original com 32 migrations restaurado externamente; composição sintética com 33 migrations e health PASS. Preservar evidências e concluir homologação real e demais critérios finais. Gate 0 NO-GO. |

A02 está homologado na cópia real. Priorizar F06/A03 e recuperação offsite (F10),
sem reabrir A02/F02 ou reconstruir A04/A05 sem defeito concreto. Priorizar A01
com OpenAI como primária temporária institucional; Gemini real permanece pendente.
Concluir os ensaios internos seguros e registrar o bloqueio preciso. A autorização do destinatário para F06 foi concedida em
08/12/2026, exclusivamente para o número de teste já cadastrado. Não implica
autorização para outros destinatários, remoção de bloqueios de privacidade,
redirecionamento de webhooks, ativação em produção ou outras cópias de dados.
Sem novos recursos pagos, alterações em produção ou outros escopos sem aprovação.
Atualizar esta matriz a cada fechamento; cada agente deve publicar um checkpoint
verificado na branch autorizada e atualizar o registro de continuidade.

### Checkpoint interno A02 — ensaio reproduzível (08/12/2026)

As CIs dos commits documentais f0d075c e d6c1460 terminaram verdes:
[backend](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48084509985)
(1429 API, 96 E2E, sem avisos) e
[widget](https://github.com/faabio3131/fm-site-novo/actions/runs/48084587801)
(32 unitários + 1 Chromium). Auditoria de dependências 48084509978 verde.
Total histórico desse par: 1558. Não atribuir essa evidência ao próximo HEAD.

A02: acrescentado planejador puro `fm_pr4_web_mapping.prepare_mapping`, sem
capacidade de editar produção ou enviar mensagens. Exige identidade revisada,
origem institucional, mapa esperado e V2 desligada; rejeita aliases e alteração
concorrente. O retorno e a reversão usam snapshots exatos da configuração.
O teste `test_fm_pr4_web_mapping.py` recria o app com mapa original, novo
mapa e rollback, usa PostgreSQL descartável/RLS e 14 conversas sintéticas,
compara os registros antes/depois e verifica o protocolo V2 e isolamento.
**CI #617 aprovada no SHA b2574b6847c72451a5025d4c2ec8ca6f2e04d7ca.** Não é restauração
de uma cópia real. Não muda autorização, flags ou Gate 0. O ensaio real com
backup cifrado continua dependente de autorização e ambiente apropriado.
O parecer independente final fica após o fechamento interno, por decisão
do Diretor; não se dispensa o parecer nem se antecipa merge/deploy.

### Incidente operacional e regressão do monitor — 08/12/2026

Evidência de referência: [CI #617](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48092827470)
no SHA `b2574b6847c72451a5025d4c2ec8ca6f2e04d7ca`, 1431 API/PostgreSQL + 96 E2E,
Ruff/mypy PASS, sem avisos no resumo Pytest. Widget na CI 48084587801
(32 unitários + 1 Chromium). Total desse par: 1560. Auditoria de dependências
48092827554 PASS. Novo HEAD requer nova CI.

O operador recuperou sessão administrativa na VPS da AnaClara, conferiu hostname e
containers; API, Web e banco saudáveis, worker e Evolution em execução. Não confundir
o host com o do NFCore. Houve instabilidade de SSH por divergência de IP público e
falha de negociação; o método exato de recuperação ainda precisa ser documentado
pelo executor que restabeleceu a sessão. Preservar regras atuais de firewall, demais
SaaS e sessão existente; nenhuma nova alteração de infraestrutura por esta PR.

Diagnóstico oficial `ops-check` retornou `fila_saida_parada` (79 registros).
Consulta PostgreSQL READ ONLY executada pelo operador em produção agrupou todos
os 79 registros como canal web, autor bot, tenants fora do institucional canônico;
78 tinham mais de 24 horas. Zero WhatsApp na população consultada. Evolution
habilitada para envio, não pausada; Meta Cloud desligada, Web habilitado, V2 desligada.
O monitor agregava respostas HTTP do Web ao outbox assíncrono de outros canais.
O Web legado não registra recibo; V2 mantém queued até ACK exato. Não inferir
entrega ao navegador nem reenviar, apagar ou marcar registros como entregues.

Correção candidata: separar canal web das métricas de atraso/falha do transporte
assíncrono em `ops/health.py`, preservando o alerta para todos os canais externos
e verificações de passos, heartbeat, eventos, templates e licenças. Testes PostgreSQL
reproduzem 79 respostas web, confirmam preservação do histórico, alerta de WhatsApp
e Messenger e impedem que recibos web mascarem falhas do transporte externo.
Nenhuma alteração real de banco, envio, worker ou configuração. CI nova pendente.

O `ai-check` real (adaptador legado, sem dados de cliente) recebeu HTTP 503 na
pergunta de preço e passou no teste de manipulação de regras (23514 ms; 1313
tokens de entrada, 575 de saída). Não certifica o V2. Próxima ação: prova sintética
limitada do V2 com modelo autorizado/reserva; evitar retentativas indiscriminadas.
F06 ainda exige destinatário dedicado autorizado, staging/rollback real e provas
de webhook/outbox/recibos. Gate 0 NO-GO. Auditoria independente apenas ao final.

### Contingência do provedor — 08/12/2026, 15h11 BRT

A [CI do monitor](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48123296526)
passou no SHA `897752b8851ce9465860508e75c88ece66b6d2b3`: 1433 API/PostgreSQL, 96 E2E;
widget anteriormente 33 PASS (total do par 1562). Auditoria de dependências
[48123296624](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48123296624)
PASS. A correção do monitor não foi implantada.

O operador confirmou a ausência do módulo V2 na imagem de produção. O ensaio
isolado com código b2574b68 e catálogo sintético, sem banco ou transporte WhatsApp,
retornou provider_error e fallback seguro; uma tentativa semântica, tokens
reportados zero, preço não respondido, RESULTADO_V2 FAIL. Não inferir custo zero.
A comparação local da chave fornecida pelo operador com a configurada em produção
retornou True, sem publicar a credencial. Em teste posterior do adaptador legado,
gemini-3.8-flash retornou HTTP 503 nos dois casos. Portanto a disponibilidade real
do provedor continua bloqueadora. Não repetir chamadas indiscriminadamente,
alterar faturamento, trocar chaves, ou ativar V2 em produção para tentar obter PASS.

Correção interna adicional: durante falha pura do provedor, uma pergunta explícita
e completa sobre preço de um único plano AtendeVendeIA pode ser respondida pelo
catálogo reconciliado, mediante a autoridade existente `validate_and_compose`.
Não é resposta do modelo nem certificado Gemini. O resultado conserva fallback=True
e provider_error. Não cria checkout, pendência de consentimento, link ou handoff;
perguntas ambíguas, múltiplas mensagens, pedido de humano, divergência de catálogo
e rejeição semântica conservam o comportamento anterior. Preços não são fixados no
código. Novas regressões HTTP simuladas; CI pendente neste novo HEAD. F01 continua
NO-GO para certificação real. F06 e restauração isolada real também permanecem
pendentes. A auditoria final continua reservada para depois do fechamento interno.

### Continuidade de fechamento — 08/12/2026

Diretor definiu concluir a engenharia interna antes da validação real do Gemini e
do parecer independente final. Faturamento do projeto Gemini postergado; não
autoriza novas despesas ou uso da chave de outro SaaS. A CI 48127599439 do SHA
13272a29 parou em duas diferenças de formatação Ruff, antes de executar Pytest.
Ruff lint, build Web e auditoria de dependências 48127599568 passaram. Aplicada
somente a formatação exigida no código e nas regressões; nova CI pendente.
A indisponibilidade real permanece registrada. Não confundir a contingência
determinística com a validação do modelo.

### Certificação interna da recuperação cifrada — 08/12/2026

A [CI integral](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48129530623)
do SHA `03f97ff5da430403297e4297d1a5224c904bf244` aprovou 1444 testes API/PostgreSQL e 96 E2E,
223 arquivos Ruff formatados, mypy strict em 222 arquivos e build Web.
Auditoria 48129531348 PASS. Widget SHA d6c14605d19b3e1ff7811c59ce3d3e8b737993
CI 48084587801: 33 PASS. Total histórico desse par 1573; as onze regressões de
contingência passaram. F01 mantém bloqueio real por disponibilidade Gemini e
faturamento adiado, sem novas chamadas pagas.

Revisão dos procedimentos de backup: a CI anterior exercitava age/rclone com
mocks e restauração PostgreSQL em teste separado. Novo ensaio usa age, rclone
(local, sem rede de armazenamento) e PostgreSQL reais com dados sintéticos,
chave descartável, dump protegido, manifesto e restauração em banco
restore_test_* vazio. Rejeita nome incorreto no manifesto e ciphertext
adulterado antes da restauração; confere migrations, contagens e RLS forçada.
O restore agora compara o manifesto ao digest do objeto exato, sem permitir
que o manifesto recebido escolha caminhos locais. CI nova requerida.
Este ensaio não prova backup real off-host, cofre externo ou recuperação real.
Não copiar dados reais ou chaves para fora do host autorizado.

A nova tentativa via Desktop Commander falhou no próprio preflight do PowerShell
(nenhum comando SSH executado). A sessão Linux interativa recuperada anteriormente
não foi invalidada por essa falha, mas sua disponibilidade atual exige confirmação.
Não contornar a verificação, alterar firewall, reiniciar serviços nem reaproveitar
acesso de outro SaaS. Para F05/F06, manter somente inspeção agregada/estado da
instância; jornadas reais exigem destinatário dedicado autorizado e ambiente
isolado. Para F03/F10, verificar existência de backup cifrado e destino de
restauração dedicado antes de copiar dados reais. Gate 0 NO-GO.

### Backup real local e próximo ensaio Web — 08/12/2026

[CI 48133297692](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48133297692)
no SHA `452ba14d14324a701becd1936a2cb1ad4b08d216`: 1445 API/PostgreSQL, 96 E2E, Web PASS,
auditoria 48133297793 PASS. Widget d6c1460: 33 PASS; total histórico 1574.
Ensaio cifrado com ferramentas reais e dados sintéticos aprovado.

Operador executou o executor oficial em modo inspect e backup-restore às 16h01 BRT.
Produção permaneceu no SHA d3a892d107e1cbd1a70963c9a46e674a8ffd7866;
o comando de backup usou main certificada bee4687f893f583ba53756cbfcc2470245a05e69
como referência, não como código implantado. Resultado BACKUP_RESTORE_OK:
PostgreSQL 16.15, migration 0032_clean_contact_names.sql, RLS forçada verificada,
checksum SHA-256 emitido e marcador local protegido. O executor excluiu sessões.
Restauração em banco separado na mesma instância, removido pelo executor.
Não prova offsite cifrado nem recuperação de credenciais com cofre externo.
Nenhuma transferência de dados, alteração do banco original ou deploy.

A inspeção agregada anterior confirmou Evolution open e histórico de recebimento,
entrega e leitura do WhatsApp legado; estados failed/uncertain existem, não devem
ser reenviados automaticamente. O mapeamento Web real ainda não foi alterado.
age/rclone não encontrados no PATH do host; nenhum .dump.age encontrado na
busca restrita ao diretório da aplicação, sem conclusão sobre armazenamento remoto.

Próximo ensaio A02: `bash scripts/ops/fm_pr4_web_rehearsal.sh <SHA-do-backup-verificado>`,
a executar pelo operador a partir de checkout revisado no host autorizado.
Scripts novos, execução real ainda pendente. Verifica checksum, permissões,
lock e recursos livres; restaura a cópia local em container PostgreSQL
descartável sem rede externa, aplica apenas migrations na cópia e usa API
candidata com Gemini mock e chaves descartáveis. Compara histórico legado
antes/depois da migration e do remapeamento/rollback, nega V2 desligada e
outros slugs, prova identidade e RLS, retry idempotente e mapa de produção
inalterado. Sem portas publicadas, envio real ou acesso a credenciais reais
de canais. A cópia deve permanecer no host; recursos temporários removidos
ao sair. Não iniciar se preflight falhar; não remover a proteção do lock.
O ensaio não altera configuração real. F06 e Gemini real permanecem pendentes;
auditoria independente ao final.

### Homologação isolada do Web — 08/12/2026, 18h34 BRT

Evidência do operador no terminal autorizado: `WEB_REHEARSAL: PASS`.
Checkout fixado em `06129234d4f43bf6f2ef2703ce1dda0b36f3abe6`, árvore
`686cd6ac911dbd683dfd3b423e8f1ab433d4b7f7`. Usou o backup local
previamente verificado, sem transferi-lo para outro ambiente externo.
Resultados observados:

- RESTORE_ISOLATED: PASS; LEGACY_WEB_CONVERSATIONS: 14.
- MIGRATIONS_ISOLATED: 1 (0033, somente na cópia).
- RLS_ISOLATION: PASS.
- FORWARD_AND_HISTORY: PASS (protocolo, retry e histórico).
- ROLLBACK_AND_HISTORY: PASS.
- PRODUCTION_MAPPING_UNCHANGED: PASS.
- WEB_REHEARSAL: PASS.

A execução foi feita em PostgreSQL temporário isolado, com transporte Gemini
simulado, sem conexões externas nem mensagens WhatsApp. A evidência de
preservação abrange os registros comparados pelo script; não é certificação
de todos os dados de produção, nem teste real do modelo ou ativação Web.
O aviso StarletteDeprecationWarning do TestClient na imagem de dependências
legada não impediu o ensaio. Não alterar dependências da produção por esse
aviso isolado; a CI da candidata passou.

[CI 48137877593](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48137877593)
no SHA acima: 1445 API/PostgreSQL, 96 E2E, Web PASS; Ruff e mypy strict PASS.
[Auditoria 48137877599](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48137877599)
PASS. Widget d6c14605d19b3e1ff7811c59ce3d3e8b737993,
[CI 48084587801](https://github.com/faabio3131/fm-site-novo/actions/runs/48084587801):
33 PASS. Total do par: 1574. Não atribuir esses resultados ao novo HEAD documental.

Próximo bloco: F06 (sete jornadas WhatsApp V2, destinatário de teste
explicitamente autorizado, webhook/recibos/outbox/painel, opt-out e isolamento);
preservar falhas e resultados incertos históricos, sem reenvio. Não redirecionar
webhooks ou modificar a instância real para homologar. F10 exige ainda
backup cifrado fora do host e restauração comprovada; F01 permanece postergado
por indisponibilidade do Gemini e decisão de faturamento. O parecer independente
F09 fica por último. Gate 0 NO-GO. Nenhum merge, deploy ou mudança de flag
autorizado por este registro.

### Autorização F06 — 08/12/2026

O Diretor confirmou que o destinatário de teste já cadastrado lhe pertence
e autorizou seu uso exclusivo nas sete jornadas controladas. Não registrar
o número, nome de contato, identificador de conversa ou conteúdo pessoal no Git.
Não solicitar nova autorização para o mesmo destinatário e escopo.
A autorização elimina a dependência de consentimento do destinatário, mas
não prova elegibilidade técnica nem autorização de mudança em produção.
Antes de enviar, conferir localmente a configuração do destinatário, identidade
institucional, privacidade, supressão e pausa manual, emitindo somente resultados
booleanos. Se o número estiver marcado como privado ou suprimido, parar:
não remover a proteção ou reutilizar seu histórico particular para a homologação.

O V2 não está instalado na produção observada. Sua flag tem escopo por tenant,
não por número; ativá-la na produção atingiria outros contatos desse tenant.
Não redirecionar o webhook ativo nem contornar o outbox para simular sucesso.
Usar ambiente de homologação separado e transporte autorizado com restrição
efetiva ao destinatário; nenhuma reativação global de pilotos, configuração de
produção, nova cobrança ou aquisição de recursos é autorizada por este aceite.
Registrar as evidências reais por jornada, distinguindo modelo simulado de
Gemini real, e interromper diante de qualquer divergência de escopo.
Nenhuma mensagem foi enviada nesta etapa. Gate 0 permanece NO-GO.

### Elegibilidade e cobertura integrada F06 — 08/12/2026

Operador comprovou por consulta somente leitura no tenant institucional:
PILOTO_CADASTRADO True, CONTATO_EXISTENTE True, CONTATO_PRIVADO False,
SUPRIMIDO False. Nenhum número ou dado pessoal registrado aqui. A consulta
não verificou pausa manual, estado da conversa ou atualização concorrente;
revalidar todos os gates imediatamente antes de eventual envio real.
CI 48168484955 e auditoria 48168485037 passaram no SHA
`95f3e97997b627a6b485b02b2aa8b5325edb7fc9`. Novo HEAD funcional requer nova CI.

Novo teste `test_fm_whatsapp_journeys.py` reúne sete cenários internos
propostos (não substituem a matriz real F06): AV com confirmação entregue,
AV sem recibo, Iron Fit anual com consentimento, informação NFCore, informação
Kordena, handoff humano e opt-out. Cada caso cria PostgreSQL descartável,
usa webhook autenticado, worker real, outbox, adaptador Evolution com
transporte simulado, recibos simulados e inbox autenticado. Confere replay,
monotonicidade, ausência de reenvio e isolamento entre tenants.
Não usa conta Gemini, telefone real ou servidor de mensagens.
CI pendente para a nova cobertura.

Para o ensaio real da candidata, o transporte precisa de instância/ambiente
de homologação efetivamente isolado ou estratégia de rollout específica
autorizada. O tenant inteiro não pode ser ativado para testar um único número.
Um sendText avulso na instância ativa não comprova o fluxo V2 e pode ser
interpretado pelo webhook de produção como atendimento manual. Não executar.
Não mudar produção, não desativar proteções e não comprar recursos.
Gate 0 NO-GO.

### Correção de lint das jornadas F06 — 08/12/2026

A [CI 48200532257](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48200532257)
no SHA `24d9fff9ff02e8c513bc915f1ab9d11430a6b4db` interrompeu o job API em Ruff E501, linha 172 de
`tests/test_fm_whatsapp_journeys.py`: 101 caracteres para o limite de 100.
Web e auditoria de dependências 48200532253 passaram; Pytest e E2E não foram
executados nesse SHA. A correção separa o nome do produto da interpolação
da pergunta e normaliza a formatação da asserção final, sem alterar
as entradas, os sete cenários, as asserções ou a implementação de produção.
Novo HEAD requer CI integral. F06 real continua pendente; não declarar
os sete cenários aprovados até os resultados oficiais. Gate 0 NO-GO.

### Correção de tipagem do recibo F06 — 08/12/2026

[CI 48212669585](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48212669585)
no SHA `f4c27bdc2313b80801db4f87cc06892a270ce903`: Ruff PASS e Web PASS; mypy strict reprovou
na linha 137 de `tests/test_fm_whatsapp_journeys.py` (Collection[str]
não permite atribuição indexada). Pytest e E2E não executados.
O dicionário do recibo foi separado em variável com tipo inferido
dict[str, str], preservando a estrutura JSON e a sequência READ, replay,
SERVER_ACK atrasado e confirmação de monotonicidade. Sem casts adicionais,
type: ignore ou relaxamento de regras. Não altera código de produção.
Novo SHA exige nova CI integral; os sete testes continuam pendentes.
Gate 0 NO-GO; nenhum envio real ou deploy.

### Fechamento da regressão interna F06 — 08/12/2026, 23h41 BRT

A [CI #627](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48213751281)
do SHA `9d9ad41f5920d11cf5d2a53c335b5751b348ba8b`, árvore `442a88368e1a60b4f654b68599c583e7f14936e3`,
terminou integralmente verde: 1452 API/PostgreSQL PASS, 96 E2E PASS,
224 arquivos Ruff formatados, mypy strict sem erros em 223 arquivos e Web
sem vulnerabilidades npm reportadas. Auditoria de dependências
[48213751328](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48213751328)
PASS. Widget PR #32 no SHA d6c14605d19b3e1ff7811c59ce3d3e8b737993,
[CI 48084587801](https://github.com/faabio3131/fm-site-novo/actions/runs/48084587801)
32 unitários + 1 Chromium PASS. Total do par: 1581.

Os sete cenários integrados internos acrescentados desde o checkpoint de
1445 testes passaram: AV com confirmação entregue, AV sem recibo, Iron Fit
anual, NFCore, Kordena, handoff e opt-out. Transporte e recibos simulados,
webhook autenticado, worker, outbox, PostgreSQL e API inbox reais da candidata.
Não equivalem a sete entregas reais, prova da interface WhatsApp ou Gemini real.
Não repetir as correções Ruff/mypy sem novo defeito concreto.

F06 real: confirmar existência de ambiente de homologação com banco,
instância de remetente e webhook separados do atendimento ativo, e
restrição efetiva de envio ao destinatário já autorizado. O container
isolado T13 observado anteriormente não está certificado como ambiente
F06; apenas sua existência não prova isolamento dos canais. Inspecionar
somente metadados não sensíveis e resultados booleanos, sem extrair
credenciais ou histórico. Caso não exista instância separada, planejar
alternativa governada sem ativação global; não redirecionar webhook ativo,
reutilizar sessão de produção ou enviar mensagens avulsas para obter PASS.
Revalidar privacidade, supressão e pausa/estado antes de qualquer envio.
Nenhuma alteração em produção, nenhum custo adicional e nenhum envio real.
F10 offsite e F01 Gemini continuam pendentes; F09 por último. Gate 0 NO-GO.
Este checkpoint documental não transfere resultados para o novo SHA.

### Incidente comercial observado no WhatsApp legado — 09/12/2026, 00h06 BRT

O operador autorizado testou a AnaClara ativa e confirmou recebimento, resposta
automática, registro no inbox e status lida. Após saudação, perguntou pelo preço
mensal do plano Essencial, sem nomear o produto. A resposta apresentou os preços
do NFCore. Resultado comercial FAIL; não atribuir a ocorrência à V2 ainda não
implantada. Não registrar identificação, número ou captura pessoal no Git.

A inspeção do legado encontrou precedência do produto histórico quando a pergunta
atual não contém alias explícito; o nome do plano não era reconhecido nesse caminho.
Na V2, a ação informativa também não vinculava um plano atual exato ao produto.
Correção candidata: gramática restrita a uma pergunta de preço completa sobre um
plano AV, sem link, compra, comparação ou instruções misturadas; precedência sobre
histórico no legado, resposta pelo catálogo reconciliado e limpeza de contexto
comercial pendente. Na V2, rejeitar proposta de produto/plano/ação incompatível,
permitir esclarecimento seguro e ampliar a contingência de preço existente.
Regressões incluem histórico NFCore, saudação, preço implícito AV, divergência de
catálogo, proposta V2 incorreta/correção e falhas HTTP simuladas. Não modificar
preços, cadastro, escopo de tenant ou consentimento de checkout.

CI documental anterior 48215336687 no SHA 51a1ef82a3f7d6e462a2b82902d318f407dbede0: 1452 API + 96 E2E,
auditoria 48215336626 PASS; widget 33 PASS no checkpoint anterior.

CI funcional [#630](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48218761222)
no SHA `70dc8a043621d31f3906f9842b6a033d1d89f8bc`, árvore
`d2e212c4dd751579e5f75f37ffc0080742e07d36`: Ruff, typecheck/lint/build Web PASS;
mypy strict FAIL (1 erro em 223 arquivos, seller.py:1409, str | None atribuído
a variável inferida como str). Pytest/PostgreSQL e E2E não executados.
[Auditoria #39](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48218761301) PASS.
A correção separa a variável da cotação AV (str) da resposta genérica opcional,
sem mudar comportamento, catálogo, guardas, testes ou configuração. Novo HEAD
exige nova CI integral; não atribuir a ele resultados anteriores. Reteste real
após homologação e autorização específica. Nenhum merge, deploy, migration,
ativação V2 ou envio nesta correção. Gate 0 NO-GO.

## Descoberta dos widgets — histórico de 07/12 (main anterior às candidatas)

O runbook histórico indica quatro repositórios. Leitura de main em 07/12/2026:

| Repositório | Caminho | Blob observado |
| --- | --- | --- |
| fm-site-novo | assets/fm-chat-widget.js | c195b7141953eb2d3752d23d6f5a27a906fee4af |
| nfcore-site | assets/fm-chat-widget.js | 64ec895ccd2d58dd69f947cdd752c2521c8374cc |
| kordena-site | assets/fm-chat-widget.js | 64ec895ccd2d58dd69f947cdd752c2521c8374cc |
| site-ironfit-core | assets/fm-chat-widget.js | 64ec895ccd2d58dd69f947cdd752c2521c8374cc |

Nenhum dos quatro envia request_id ou ack_reply_id. O widget FM ainda cria sessões
com timestamp e Math.random, não UUIDv4; mantém FAQ contingencial local e acrescenta
catálogo após a resposta do backend. Não homologar esse comportamento como V2.
Apenas o slug fm pode entrar na cognição institucional; preservar os outros tenants,
CORS, configuração de canal e compatibilidade legada. A diferença de blobs exige
revisão individual e não substituição indiscriminada. Alterações nos sites devem
ocorrer em candidatas próprias, não em main/Pages de produção.

O mapeamento fm histórico em WEB_CHAT_WIDGET_RUNBOOK.md era de um tenant web separado.
O V2 exige o mesmo UUID do tenant institucional canônico. Não assumir que a configuração
histórica continua efetiva, não remapear automaticamente e não migrar conversas.

## Procedimento de reconciliação somente leitura

`python -m fm_seller.ops.fm_pr4_preflight --target <uuid> --fm <uuid> --iron <uuid> --nfcore <uuid> --kordena <uuid>`

Os cinco IDs devem ser confirmados pela operação. Usa a autoridade operacional e projeção
do importador existente, uma transação PostgreSQL REPEATABLE READ READ ONLY e predicados
de tenant. Verifica identidade, flag desligada, mapeamento, origens, presença de configuração
Gemini/Evolution, estado do tenant/plano/persona, conexão registrada única e comparação
exata das ofertas e FAQs projetadas. Emite somente códigos, contagens e digest;
não imprime credenciais, payloads, preços, URLs, nomes de clientes ou mensagens.
Código 0 significa somente que o subconjunto read-only passou. O relatório sempre diz
NO-GO e conserva dependências externas; conexão registrada não é prova do provedor.
A comparação com os 11 checkouts reais foi feita posteriormente, conforme estado vigente.
A revisão de conhecimentos adicionais e revalidação após mudanças continuam obrigatórias. Não executar importação ou corrigir divergências sem
aprovação específica.

## Critérios originais da matriz de certificação (histórico; ver estado vigente acima)

| Gate | Critério | Evidência requerida |
| --- | --- | --- |
| G0-A | Catálogo/persona/slugs | Relatório read-only sem lacunas + validação da fonte Cakto e origem dos dados |
| G0-B | Widget | UUIDv4 seguro; ID estável por retry; ACK após render da resposta exata; serialização; isolamento, fallback e handoff; browser real em staging |
| G0-C | Gemini | Jornada sintética com API real e orçamento limitado; prova de adapter V2, schema, tokens, latência, guardas e avaliação humana |
| G0-D | Evolution | Instância e tenant conferidos; somente destinatário de teste explicitamente autorizado; recibo real delivered/read, opt-out, revogação e sem outros envios |
| G0-E | Cumulativa | CI, auditoria independente vinculada ao SHA, riscos residuais e autorização executiva separada |

Não usar dados pessoais de clientes na homologação. Não habilitar flag em produção
nem contornar o outbox para obter evidência. O envio real e a ativação dependem do
ambiente isolado e dos controles/autorizações exigidos. PR #150 e production preservadas.

## Reconciliação inicial observada em 07/12/2026 (histórico)

Consulta real em transação somente leitura: 11/11 ofertas coincidentes (3 AV e 8 Iron),
95 conhecimentos ativos, 80/81 FAQs projetadas coincidentes. A única diferença era a
introdução do NFCore, atualizada por decisão do Diretor (Motor Fiscal Próprio, reforma
tributária, Core Cognitivo, Sentinela e oportunidades condicionadas de economia).
A projeção passa a conservar esse conteúdo específico; as demais comparações continuam
exatas. Nenhum cadastro foi sobrescrito. A nova projeção precisa de revalidação real.

O slug fm aponta ao tenant web legado (14 conversas no momento da consulta).
A troca deve preservar os registros existentes no tenant de origem, sem transferência
ou alteração dos demais slugs. Preparar a mudança de configuração para a liberação
coordenada do widget e do backend, após a certificação e autorização explícita.

Widget candidato: fm-site-novo PR #32, SHA 975a5ad4278ed828f123b1bed7a331d672ac7021,
CI 47969880258 (31 testes). Persistência de UUID por aba, sem armazenar recibo ou
consentimento. Teste de navegador real ainda exigido.

## Verificação de 08/12 e procedimento de mapeamento

Preflight no PostgreSQL de produção com o código b33a3a1f, em REPEATABLE READ READ ONLY.
81/81 conhecimentos projetados e 11/11 ofertas reconciliados, 95 conhecimentos ativos.
Digest da projeção dcd059ae4d63f6848d5569f8d9e5269412e5fed2bc038707713a84a86309e744.
A única divergência de configuração registrada foi o slug fm. As 14 conversas
históricas continuam no tenant Web de origem. A instância derivada do tenant respondeu
open ao adaptador Evolution. Entrega WhatsApp real exige piloto autorizado.

Na homologação isolada, guardar a configuração atual de FM_WEB_CHAT_TENANTS no
controle de configuração restrito. Comparar todos os pares e substituir apenas
o valor de fm pelo UUID conferido em FM_PILOT_GREETING_TENANT_ID. Recusar UUID
já associado a outro slug e conferir as origens permitidas. Manter os registros
históricos com os respectivos tenants e identidades originais. Rodar o preflight
com os quatro IDs das fontes originais, inclusive a origem FM legada.
No ambiente isolado, habilitar V2, enviar POST /v1/web/chat/v2 pelo widget
institucional e conferir protocolo, request_id, ACK e isolamento. Repetir com
a flag desligada e exigir HTTP 409. Para testar a reversão, retirar o opt-in
do widget, desabilitar V2, restaurar o mapa registrado e comparar todos os pares
e as contagens históricas. Qualquer alteração em produção exige autorização.

Gemini listou o modelo configurado gemini-3.1-flash-lite, mas generateContent
retornou 503. No ensaio sintético com reserva gemini-3.5-flash-lite, o caminho
de fallback respondeu ao teste de manipulação sem conceder desconto. Na consulta
de preço, ambos retornaram 503 e o sistema não anunciou valor. A reserva foi
usada somente no ensaio. Gate 0 permanece NO-GO.


### CI #646 e ativação técnica isolada — 09/12/2026

SHA funcional `bdc4bc27306e4ca2378488d9904727c57b7c44a1`, árvore `9bcfea64d519226d0f7d0faf4ac940e15f4f51ad`. [CI #646](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48423171149) PASS; demais três workflows do SHA PASS. Executor remoto com checksum conferido, saída 0: HML_CERTIFIED_IMAGE_PREFLIGHT_PASS, HML_ONLY_API_WORKER_IMAGES_CHANGED_PASS, HML_API_WEB_READY_PASS, HML_FRESH_WORKER_HEARTBEAT_PASS, HML_KNOWLEDGE_SMOKE_PASS, HML_PRODUCTION_DB_WEB_UNCHANGED_PASS e HML_BDC4BC27_ACTIVATED. Ativação somente no laboratório, sem rebuild. Não repetir ativação. Próximo gate: credenciais próprias de homologação, modelos autorizados e teto de consumo explícito, privacidade e saída restrita aos provedores. Gemini primário, OpenAI reserva; homologação real e chats pendentes. WhatsApp exige transporte separado e restrição ao destinatário autorizado. Gate 0 NO-GO para release; sem merge ou promoção. Novo HEAD documental exige CI própria.

### Homologação comercial local — 10/12/2026

SHA funcional bdc4bc27306e4ca2378488d9904727c57b7c44a1, árvore
9bcfea64d519226d0f7d0faf4ac940e15f4f51ad. CI #646 PASS (1509 API/PostgreSQL
+ 96 E2E); CI documental #647 PASS no c66bd4aa488dfbef9fe8be86b188dc4d722f3f84
([execução](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48444361212)).
Comparação desses SHAs: apenas documentação. Não reconstruir imagem.

Preflight real no laboratório confirmou API/Worker bdc4bc27 ativos, ready,
redes internas, configuração test, Gemini/OpenAI sem credenciais,
reserva e Evolution desligadas. Executor local com checksum
aa8ab939e231ab09d0a1190d22282d9c367c27b4a2f133c5840ff844063ec2c8
verificado e saída 0. Foram preparados quatro tenants exclusivamente
sintéticos no PostgreSQL isolado (reutilizado o tenant institucional,
três tenants de produto separados). Overlay privado altera somente
FM_WEB_CHAT_ENABLED, FM_WEB_CHAT_TENANTS e FM_WEB_CHAT_ORIGINS de API/Worker.
Web e banco preservados; rollback de configuração disponível. Mapa FM
reconciliado no laboratório, sem alteração do mapa de produção.

Ensaio HTTP pelo loopback da Web instalada:
- FM: endpoint V2, FAQ original AV, resposta cadastrada, recibo e request_id.
- NFCore, Iron Fit Core e Kordena: endpoint legado, FAQ própria, HTTP 200.
- Todos: HML_SITE_LOCAL_PASS; HML_FOUR_SITES_ZERO_TOKENS_PASS.
- HML_WEB_ONLY_CONFIGURATION_DELTA_PASS, HML_WEB_LOCAL_READY_PASS,
  HML_WEB_LOCAL_PRODUCTION_UNCHANGED_PASS, HML_FOUR_SITE_LOCAL_READY.
Nenhum cliente real, nenhum envio, nenhuma chamada paga, nenhum acesso
ao domínio público. Não atribuir esse ensaio à IA real ou ao widget no
navegador público. Não repetir o setup sintético sem reconciliar o marcador
operacional privado e o overlay ativo.

OpenAI: chave anterior do diagnóstico não foi persistida; não há credencial
configurada no laboratório nem no ambiente Windows consultado. Preparado
diagnóstico privado da reserva com a árvore fonte funcional certificada
7511248102c58f48fb47dc8bf1821a209e85b398, modelo gpt-6-luna, entrada oculta
em terminal visível do operador, uma chamada HTTP real no máximo,
1024 tokens máximos de saída, destino exato api.openai.com, store=false,
sem banco ou dados pessoais. Gemini 503 simulado nesse diagnóstico;
não é teste da disponibilidade real do Gemini. Preflight de fonte e
dependências PASS. Chave ainda não fornecida e nenhum resultado pago
confirmado nesta execução. Não coletar chave do navegador/chat/produção,
nem repetir chamada automaticamente. Gemini aguarda regularização do
provedor. Ativação do fallback da aplicação exige ambas as credenciais,
orçamento e egress controlados; não usar chave fictícia em operação real.
WhatsApp mantém transporte desligado até comprovar instância dedicada,
destinatário já autorizado e guardas. F07 real, F09 final e release
permanecem pendentes. Gate 0 NO-GO. Novo HEAD documental exige CI própria.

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


### OpenAI primária temporária — decisão do Diretor (10/12/2026)

CI [#649](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48465027049)
e quatro workflows PASS no SHA `feca4ed16b8bc0a84748a8f140d76086fd534f7f`.
O Diretor informou que o pré-pagamento mínimo do Gemini está indisponível
financeiramente e autorizou avançar sem esse provedor. A tentativa de
entrada Gemini foi rejeitada pelo formato, sem prova de chamada real.
Armazenamento da chave OpenAI informado no checkpoint operacional anterior;
não revalidado no servidor neste bloco. Não pedir nova chave pelo chat.
A configuração anterior exige as duas chaves e desabilita o adaptador
sem Gemini. Esta candidata introduz opt-in exclusivo
`FM_AI_OPENAI_PRIMARY_ENABLED=true`, incompatível com
`FM_AI_OPENAI_FALLBACK_ENABLED=true`, reutilizando a porta, o adaptador,
os contratos e a autoridade de catálogo existentes. Sem Gemini, outros
tenants continuam sem provedor real e áudio permanece dependente de Gemini.
O modo test continua simulado. A origem e o mapeamento dos quatro sites
mantêm os guardas existentes; V2 preserva identidade e contingência interna.
O modo original Gemini -> OpenAI permanece disponível após regularização.
Não relaxar os gates de piloto, a auditoria ou o preflight Gemini real.

Próximo gate: CI dos quatro workflows no novo SHA; depois construir apenas
API/Worker da candidata certificada no laboratório, preservar banco/Web,
conferir segredo existente sem expô-lo, configuração segura não-test,
egress restrito e teto de consumo explícito. Validar OpenAI -> contingência
no runtime sem repetir diagnóstico pago aprovado; seguir F06/F07, chats
dos quatro sites e WhatsApp dedicado com destinatário autorizado.
Nenhum merge, deploy, chamada paga ou alteração de servidor neste bloco.
F09 independente ao final; Gemini e Gate 0 de release continuam pendentes.

### Checkpoint CI #650 — 10/12/2026

[CI #650](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/48470147762)
no SHA `0dcd7c91985eac1600b19e13e2a70020fcb69d06`: Web PASS; Ruff E501 em tests/test_web_chat.py:206
(102/100 caracteres). Mypy, Pytest e E2E não executados nessa CI.
Auditoria #59, NPM #61 e contrato Contabo #118 PASS. Corrigida somente
a quebra de linha do decorador parametrizado, sem alterar asserções.
Em worktree isolada no Windows, Ruff 0.16.1 check e format (226 arquivos),
32 testes direcionados de OpenAI/configuração e mypy (138 fontes) PASS,
processo com saída 0. Não confundir com CI oficial ou teste real no VPS.
Nova CI integral obrigatória; manter Gate 0 NO-GO, sem merge/deploy.

### Chave OpenAI do painel na V2 da FM — decisão do Diretor (10/12/2026)

Contexto: produção `2408547` (V2 padrão no WhatsApp da FM) respondeu a
contingência interna ("Não consegui confirmar esse detalhe…"), indício de
provedor indisponível (Gemini sem crédito; `FM_AI_OPENAI_*` não comprovado
no servidor). O Diretor salvou a chave OpenAI no cadastro "Modelo de IA
próprio" (`ai_model`) e, em 10/12, aprovou que a AnaClara use esse cadastro.
**Substitui**, apenas para o tenant institucional da FM, a regra de
09/12 que mantinha `ai_model` separado de `FM_AI_OPENAI_*`.

Configuração vigente nesta candidata (PR #176, SHA de referência
`a75856aab81bf8ce00ee0a30b9cac4a7c23658c0` + este checkpoint documental):
- Turno V2 do WhatsApp da FM: chave do painel primeiro (provedor contendo
  "OpenAI"/"GPT"); modelo da plataforma como reserva só em `provider_error`.
  Outros tenants, web, áudio e o caminho legado inalterados.
- Modelo: campo opcional "Modelo" do painel, senão `FM_AI_OPENAI_MODEL`,
  senão `gpt-6-luna` (aprovado em chamada real de 10/12, seção acima).
- "Testar conexão" de `ai_model`: uma chamada real mínima à OpenAI; só marca
  "conectada" com HTTP 200 e contrato válido; mensagens por status
  (401/402/403/404/429/timeout/rede). Chave apenas no cabeçalho, nunca em log.
- Falha de provedor na V2: mensagem honesta de instabilidade; na repetição,
  oferece atendimento humano. Memória confirmada preservada.

Evidência: Ruff, format, mypy e Pytest integral locais PASS; testes novos em
`tests/test_tenant_ai.py` (sintéticos, MockTransport). Limitações: chamada
real em produção e leitura da chave pelo worker no VPS não comprovadas.
Pendências: CI dos quatro workflows no HEAD; após aprovação do Diretor,
merge e promoção; então "Testar conexão" no painel e uma pergunta real no
WhatsApp da FM. Próxima ação: aguardar CI e a decisão de merge/promoção.

### Bateria real de 10/12 e correções — PR #177 (10/12/2026)

Base: produção `f1b1c3f` (PR #176). Bateria **real** de 15 perguntas no WhatsApp da FM
feita pelo Diretor em 10/12 (16h08–16h23 BRT). Resultado: 1, 3, 4, 6, 12 OK; 2 e 8
longas; 5 (receita) fora de escopo respondida; 7 (Pix) contingência robótica; 11
(280 alunos) sem indicação; 13–15 sem resposta por `MAX_BOT_REPLIES_PER_HOUR=10` com
adiamento mudo; 9 (áudio) sem transcrição (Gemini sem crédito).

Correções nesta candidata (escopo: tenant institucional da FM, caminho V2):
- Limite por hora do WhatsApp institucional: 40; ao atingir, um aviso ao cliente por
  janela e mensagens preservadas para a reabertura. Web inalterada.
- Prompt: 2–3 frases, sem ressalvas genéricas, escopo só FM, uso do dado informado
  pelo cliente; rótulo da matriz "DISPONÍVEL" sem sufixo.
- Pix/dados de pagamento: recusa fixa segura; contingência mais humana.
- Primeiro contato (nenhuma resposta anterior do bot): apresentação fixa e
  "Com quem eu falo?"; saudação isolada respondida sem modelo; essa pergunta passa a
  valer como evidência de nome.
- Iron Fit por alunos: faixas publicadas em ironfitcore.com.br/#planos, informadas
  pelo Diretor (Start ≤100, Growth ≤300, Scale ≤700, Enterprise ≤1.500; acima,
  Enterprise sob consulta). Preços apenas das ofertas cadastradas. Atalho só para
  pedido de indicação/porte, sem plano nomeado, link ou período.

Evidência: Ruff, format, mypy e Pytest integral locais PASS no SHA de referência
`b2ca64e` + revisões desta PR; testes **sintéticos** em `tests/test_tenant_ai.py` e
jornadas atualizadas. Limitações: nada disso foi verificado no WhatsApp real; áudio
segue dependente do Gemini. Pendências: CI dos quatro workflows no HEAD; aprovação do
Diretor; merge e promoção única; repetir a bateria real. Próxima ação: aguardar CI e a
decisão do Diretor.

### Aceite do destinatário interno

| Etapa | Critério | Evidência exigida |
| --- | --- | --- |
| Interna | Mensagens pendentes não passam pela IA nem entram na fila humana após cadastro ou descadastro | Regressão PostgreSQL isolado na candidata |
| Interna | Áudio interno não renova a janela; comandos de texto controlam ativação e saída | Regressão da API e texto visível no painel |
| Integração | Candidata com os quatro checks verdes no SHA exato | CI do GitHub, sem presumir deploy |
| Operacional | Um aviso genérico no aparelho de suporte, com link para fila autenticada, sem dados do cliente | Ensaio real autorizado após confirmar o SHA na Contabo |

Escopo e referência: [checkpoint de suporte](ANACLARA_DESTINATARIO_INTERNO_AVISOS_2026-12-16.md).

Na candidata para contato pessoal, verificar também: marcação pessoal
preservada; comando de texto abre janela sem usar conversas anteriores;
mensagem comum ao mesmo destinatário não sai; aviso operacional simulado
sai uma vez; descadastro continua vigente. Não promover sem CI no SHA
exato e autorização. Não confundir simulação com entrega real.

### Cronograma operacional do aviso interno — 16/12/2026

| Etapa | Estado | Evidência ou condição para avançar |
| --- | --- | --- |
| PR #187: correção do contato pessoal | Integrada e promovida no GitHub, instalação não confirmada | A [promoção #21](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/49837543635) aponta para `64203d0`. A última inspeção da Contabo mostrou `0b50d5e`. |
| PR #188: validação da promoção | Candidata, aguarda CI no novo HEAD | O agendador consulta o mesmo workflow sem os filtros quando a lista filtrada não comprova a promoção; os critérios de aprovação não mudam. |
| PR #188: auditoria de dependências | Correção incluída; aguarda auditoria no novo HEAD | No `10f6915`, [API, Web e E2E](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/49852777911) e [contrato do agendador](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/49852778597) passaram. A [auditoria Node](https://github.com/faabio3131/fm-vendedor-recuperacao-vendas/actions/runs/49852778706) falhou no `semver`. O lockfile usa agora `7.8.6` em produção e `6.3.2` nos consumidores de desenvolvimento, conforme [GHSA-rfgr-cjwv-66j6](https://github.com/advisories/GHSA-rfgr-cjwv-66j6). |
| Merge e instalação do agendador | Pendentes, decisões separadas | CI do HEAD, autorização de merge e CI pós-merge. Validar a consulta alternativa no host sem aplicar mudanças; obter autorização específica para instalar o agendador e promover o SHA exato. |
| Aceite operacional do WhatsApp | Pendente | Confirmar o SHA e a saúde na Contabo. Separar o destinatário interno do contato de teste e comprovar exatamente um aviso, sem dados do cliente. |

A CI de uma revisão anterior não certifica o novo commit. Merge, instalação ou publicação não estão autorizados por este registro.

### Teste real de 10–11/12 — troca de assunto e link sem oferta (13/12/2026)

Base original: `main` em `63b8c85` (PR #177); atualizada com `main` em `33f892f` (PR #191) em 19/12. Falhas observadas pelo Diretor no painel, na
conversa de teste de 10/12 (23h BRT) e no relato de 11/12:
1. Depois de explicar o Kordena, a pergunta "Tenho um escritório de advocacia, o que
   você tem para mim" recebeu "não consegui te responder isso direito sobre Kordena".
   Causa: as duas propostas do modelo foram rejeitadas pela governança (o código exato
   fica no registro `fm.cognition.turn`, não acessível deste ambiente) e a contingência
   reaproveitou o produto da memória quando a mensagem atual não citava produto.
   Correção: se a mensagem nomeia um segmento de negócio e nenhum produto, a
   contingência não cita nem arrasta o produto anterior (memória limpa, troca marcada).
   Propostas plausíveis para escritório de advocacia passam na governança (testadas).
2. Pedido de link do Kordena e do NFCore recusado sem caminho. Causa: NFCore é só
   informativo e o Kordena ainda não tem ofertas mensal/anual com checkout Cakto
   cadastradas na época (resolvido em 14/12, ver PR #192). Correção: a recusa continua sem inventar link,
   mas oferece explicar produto e planos e cita "atendimento humano"; o mesmo vale
   para a instrução ao modelo e para a dica de nova tentativa `checkout_not_allowed`.
3. Recusa de Pix: comportamento correto, já aponta o checkout oficial. Sem mudança.

Evidência: Ruff, format, mypy e Pytest integral locais PASS (Postgres 16 local);
testes **sintéticos** novos em `tests/test_fm_cognition.py` e `tests/test_fm_portfolio.py`.
Limitações: nada verificado no WhatsApp real; o motivo exato da rejeição de 10/12
depende do registro de produção. Pendências e ordem de liberação: ver o cronograma
de liberação da Ana Clara (19/12). Gate 0 segue NO-GO.

### Kordena com 4 planos — 19/12/2026

Base: `main` em `33f892f` (PR #191). Em 14/12 o Kordena passou a ter quatro planos
(Essencial, Profissional, Avançado, Rede), cada um mensal e anual, com 8 produtos
ativos na Cakto. Em 19/12 o Diretor informou que a integração Cakto→Kordena está
ligada em produção (a compra ativa a assinatura) e autorizou ativar os links na
Ana Clara. A versão em `main` só reconhecia o cadastro antigo de um plano
("Kordena mensal/anual") e falhava fechada: não listava os planos nem enviava link.

Nesta candidata:
- Catálogo do Kordena aceita as 8 ofertas `Kordena <Plano> (<período>)` ou com o nome
  da Cakto (`KORDENA ESSENCIAL — Plano Anual`), com preço do cadastro; o cadastro
  antigo de um plano continua aceito.
- A lista mostra só preços. O link sai apenas quando a oferta exata tem checkout
  Cakto e há escolha atual de plano e período. Uma oferta com outro endereço https
  mostra o preço sem link (útil para suspender a venda sem mudar código).
- Resposta de valores não mostra preço anual como mensal com o nome da Cakto.
- Caminho antigo pergunta plano e período quando há 4 planos.

Evidência: Ruff, format, mypy e Pytest integral locais PASS (Postgres 16 local);
testes **sintéticos** em `tests/test_fm_governance.py`. Limitações: unidade extra do
Rede não é oferta de checkout; nada verificado no WhatsApp real. Gate 0 segue NO-GO.

### Cronograma de liberação da Ana Clara — 19/12/2026

Fonte única do estado da Ana Clara FM a partir desta data. Merge, promoção e
mudança de cadastro em produção dependem de autorização do Diretor em cada etapa.

| # | Etapa | Estado em 19/12 | Condição para avançar |
| --- | --- | --- | --- |
| 1 | PR #190 — reserva OpenAI sem esgotar retentativas do Gemini | Mesclada em 19/12 (aprovação do Diretor) | — |
| 2 | PR #179 — troca de assunto e recusa de link com próximo passo | Mesclada em 19/12 (aprovação do Diretor) | — |
| 3 | PR #192 — Kordena com 4 planos | Mesclada em 19/12 (aprovação do Diretor) | — |
| 4 | PR #178 — preço anual e link no chat do site | Mesclada em 19/12 (aprovação do Diretor) | — |
| 5 | Promoção única do SHA final para a Contabo | `production` em `f41ac3a` em 19/12 (workflow de promoção com sucesso, CI verde) | Confirmar o SHA em execução: não há endpoint público com o SHA; a conversa de teste da etapa 7 confirma o comportamento novo |
| 6 | Cadastro das 8 ofertas do Kordena no painel da FM | Feito em 19/12: `Kordena <Plano> (<período>)`, categoria `FMPORTFOLIO:Kordena`, preço e checkout Cakto de cada uma; 4 respostas de conhecimento que diziam "comercialização não liberada" ou só o plano antigo foram desativadas (reversível) | — |
| 7 | Conversa de teste e golden eval de 16 cenários no WhatsApp real | Teste de 19/12 falhou: nenhum link do Kordena. 20/12: PR 194 refeita com o núcleo cognitivo no comando (ver seção de 20/12) | Aprovação, merge e promoção da PR 194; depois as 10 conversas do Diretor, os 16 cenários e um aviso real de atendimento humano. O "Testar conversa" do painel usa o simulador genérico e não reproduz a Ana Clara |

### Teste real do link do Kordena — 19/12/2026, 20h49 BRT

Após a promoção de `f41ac3a` e o cadastro das 8 ofertas, o Diretor escreveu no WhatsApp
da FM "Quero o Kordena essencial mensal" e depois "Quero o link do Kordena essencial
mensal". Nenhum link saiu: as duas respostas foram a contingência genérica.

Causa reproduzida com o catálogo sintético equivalente: o envio de link exige pedido
explícito ("manda/envia o link", "quero contratar/assinar"). "Quero o link do ..." não
contava, e "Quero o <produto> <plano> <período>" precisa de confirmação. Nos dois casos
a proposta `send_checkout_link` do modelo foi recusada por `checkout_consent` duas vezes
e a Ana Clara caiu na contingência, em vez de pedir a confirmação.

Primeira correção (lista de frases e pergunta pronta) **não aprovada** pelo Diretor em
20/12: a Ana Clara tem núcleo cognitivo e deve conversar de forma quase humana, sem
gatilhos por frase nem respostas automáticas. Diagnóstico de 20/12: o núcleo está
ligado (a contingência genérica só sai depois que o modelo responde e a governança
recusa; com o modelo fora do ar o texto seria o de instabilidade).

### Núcleo cognitivo no comando — 20/12/2026 (PR 194, rascunho)

1. **Link pela conversa:** a intenção de compra é a leitura do modelo. O backend confere
   só fatos: oferta ativa com checkout liberado, produto, plano e período ditos na
   conversa (mensagem atual, oferta entregue pela Ana Clara ou mensagens anteriores do
   cliente quando a atual completa a escolha; "sim" sozinho só aceita oferta recebida),
   link externo recebido e recusa ou adiamento na mensagem atual.
2. **Três propostas:** a recusada volta ao modelo com o motivo; a última pede resposta
   natural sem ação comercial. A contingência genérica fica para falha do provedor.
3. **Sem respostas prontas antes do modelo** (V2): saudação, identidade, preço do AV,
   plano do Iron Fit por alunos, setor de beleza e FAQ copiada. Os fatos vão no contexto
   (catálogo com preço e `max_students` do Iron Fit). Com o modelo fora do ar, saudação
   simples e preço exato do AV continuam como reserva.
4. **Travas reais:** valores escritos pelo modelo são conferidos frase a frase contra o
   catálogo (preço e franquia do plano nomeado, ou soma de até 4 preços como total);
   número dito pelo próprio cliente não conta como franquia; links sempre do backend;
   NFCore sem convite de contratação; rede do Iron Fit sob consulta; avaliação da equipe
   de desenvolvimento mantém consentimento explícito.
5. **Plano recomendado:** ao recomendar um plano, só os preços dele são anexados.

Testes **sintéticos** (modelo falso): Ruff, format, mypy e Pytest integral locais PASS.
Pendências: CI, aprovação, merge, promoção e as 10 conversas reais do Diretor (5 médias,
3 avançadas, 2 complexas) na versão publicada.

### Iron Fit Core: planos oficiais e teste de 30 dias — 24/12/2026 (Go-Live Bloco 2, rascunho)

Política comercial travada pelo Diretor, alinhada aos Termos de Uso do Iron Fit Core
(versão 2026-11-28) e ao Go-Live Bloco 1 do backend do Iron Fit: teste grátis de 30 dias,
sem cartão, até 15 alunos ativos, 10 treinos gerados por IA e 20 assistências de IA por mês;
planos Start (R$ 147/mês, R$ 1.428/ano, 100 alunos, 50 treinos IA), Growth (R$ 297, R$ 2.964,
300, 200), Scale (R$ 497, R$ 5.004, 700, 500) e Enterprise (R$ 897, R$ 8.964, 1.500, 750).

1. **Fatos publicados no código, nunca escritos pelo modelo:** `portfolio.IRON_TIER_AI_WORKOUTS`
   e os números do teste. `list_iron_plans` anexa, depois dos preços cadastrados, uma linha de
   limites por plano e a linha do teste; ao recomendar um plano, só a linha dele aparece.
2. **Contexto do núcleo cognitivo:** o catálogo leva `ai_workouts_monthly` ao lado de
   `max_students`; dossiê e instrução dizem "teste grátis de 30 dias, sem cartão de crédito" e
   mandam os números de alunos e treinos pela ação de catálogo. A trava de quantidades
   inventadas continua: "até 15 alunos" escrito pelo modelo segue recusado.
3. **Preços continuam vindo só das ofertas cadastradas** (tabela `offers` do tenant). O código
   não fixa preço.
4. **Base de conhecimento em produção:** as respostas cadastradas em `knowledge_items` do tenant
   Iron Fit não foram lidas nem alteradas (VPS em manutenção, sem acesso). Antes da publicação,
   conferir se alguma resposta ainda cita prazo de teste diferente de 30 dias.
5. **Widget:** acentos quebrados e o botão de fechar ilegível vinham do arquivo
   `assets/fm-chat-widget.js` lido com charset diferente de UTF-8. Correção na PR do
   `site-ironfit-core` (textos em escapes `\uXXXX`, fechar em SVG, mensagens como texto puro).
   O mesmo arquivo dos sites da FM, NFCore e Kordena precisa receber a mesma versão.

Testes **sintéticos**: `tests/test_iron_go_live_bloco2.py`; Ruff, format, mypy e Pytest
integral locais com PostgreSQL 16. Pendências: CI, aprovação, merge, promoção e conversa
real no site do Iron Fit depois da publicação.

## Despedidas no WhatsApp — 28/12/2026

Base `dbf48d4abaee5b2df9c394b6cc4ce08558625188`, branch `fix/anaclara-whatsapp-despedidas`. O worker respondia a
cada despedida com ID novo. O teste de regressão reproduziu `replied` em vez de `ignored`.
A Ana Clara institucional agora consome despedidas curtas reconhecidas sem gerar uma
resposta. A mensagem fica no histórico. Uma solicitação no mesmo lote continua elegível.

| Prova | Resultado local |
| --- | --- |
| Quatro despedidas, IDs diferentes | Zero chamadas ao modelo e zero respostas |
| Retomada, lote misto, perguntas, fluxo legado | 10 casos de regressão aprovados no total |
| PostgreSQL 16.2 isolado e provedores simulados | 231 testes aprovados em sete suítes |
| Ruff e mypy estrito | Ambos os arquivos Python alterados aprovados |

Suítes em apps/api/tests — test_fm_operational, test_fm_whatsapp_journeys, test_ai_seller,
test_evolution_human_reply, test_optout_phrases, test_whatsapp_inbound e test_pilot_greeting.
Um aviso de depreciação do TestClient. Não há identificação genérica de bots.
Mensagens fora dos padrões podem receber resposta. Aguardar workflow CI do novo SHA,
revisão e autorização. Homologação real e produção pendentes. Nenhum envio externo.

## Ciclos entre atendentes no WhatsApp — 28/12/2026

PR #196 em Draft, branch `fix/anaclara-whatsapp-despedidas`.
Base da revisão `af44f13873d0e2b1f14e9dce6abe3c91bab4eacf`.
O protocolo de atendimento e a autoridade comercial permanecem os mesmos.
O worker filtra a mensagem inteira no WhatsApp institucional antes de chamar o
modelo. A decisão vale só para a mensagem recebida, sem pausa permanente, novo
estado de conversa, resposta pronta ou autorização de compra.

| Prova sintética | Resultado |
| --- | --- |
| Despedida com nome em minúsculas, agradecimento, saudação de serviço e ausência | 4 mensagens com IDs diferentes por cenário, sem chamadas à IA ou respostas |
| Menu numérico, cortesias alternadas, despedida longa e reação isolada | 4 mensagens com IDs diferentes por cenário, sem chamadas à IA ou respostas |
| Retomada em cada cenário | Uma solicitação válida no meio do lote gera uma única resposta |
| Perguntas, pedidos, transferência e descadastro | Regressão com 15 entradas que devem passar pelo filtro e um cenário de transferência e opt-out |
| Web | Typecheck, lint, build e 102 testes Playwright em Chromium, desktop, tablet e celular |

Os oito casos falhavam antes da correção. As provas usam PostgreSQL 16.2 local,
dados sintéticos e provedores simulados. O filtro pode silenciar uma cortesia
humana isolada. Não identifica remetentes como robôs. Mensagens fora dos
padrões reconhecidos seguem o fluxo normal, incluindo perguntas repetidas.

### Verificação local e próxima etapa

- API em PostgreSQL 16.2 com ferramentas de restauração obrigatórias. Na primeira
  execução houve quatro falhas por falta de socksio no ambiente com proxy e
  um erro no encerramento de conexão do banco descartável. Após instalar socksio
  apenas no executor, os cinco casos passaram isoladamente. Repetição completa
  em banco novo com os mesmos papéis, 1.680 testes aprovados, nenhum pulado.
- Ruff e formatação aprovados, mypy estrito em 231 arquivos, ensaio de backup
  sintético aprovado. Playwright executado com Chromium 158 isolado após
  detectar que o binário do sistema estava ausente.
- Próxima etapa. Confirmar os jobs API, Web e E2E do workflow CI no novo HEAD
  da #196, incluindo a verificação Docker indisponível localmente. Manter Draft.
  Sem homologação no canal real, integração ou promoção de produção.
