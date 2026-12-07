# AnaClara institucional — PR 2/4: núcleo cognitivo Gemini v2

## Identidade e limites

Base certificada: `254d11393622dc82b85170af8124eeea77b31ad8`, PR #169 / R3 Gemini.
A integração está condicionada à revisão independente, CI integral e autorização do Diretor por SHA.
**Gate 0 continua NO-GO.** Nenhuma alteração em produção, migrations, configuração, dados reais,
envio WhatsApp, tenants comuns ou PR #150. O caminho legado permanece ativo e intacto até a PR 3;
esta PR não faz o atendimento de produção usar v2.

## Fluxo canônico isolado

1. O chamador fornece um `FmTurn` criado no backend: autorização institucional comprovada,
   lote inbound original, ofertas e planos do tenant, FAQs brutas, histórico anterior entregue,
   memória, nome, timestamp, identificador inbound e atestado da última entrega real.
2. `run_fm_cognition` recusa escopo não institucional. A projeção local limita histórico,
   mensagens e tamanho total; elimina campos arbitrários da memória, URLs, valores históricos
   renderizados e formas reconhecíveis de credenciais/identificadores. Não envia descrições
   brutas, checkout, preço monetário nem objetos de banco ao modelo. A minimização não é DLP
   universal: o chamador não deve incluir segredos ou dados desnecessários.
3. `GeminiModel.reply_fm` usa o mesmo cliente, chave no cabeçalho, política de transporte e
   configuração de modelo/raciocínio existentes. Prompt institucional contém dossiê e matriz
   versionada da PR 1. O contexto dinâmico é JSON de dados em mensagem user, não instrução de
   sistema. O contrato JSON v2 pede reply_text natural, intent, products_in_focus,
   capability_ids, commercial_action, topic_switched e os cinco campos opcionais governados.
4. Parser do provedor recusa envelope inválido, término não STOP, chaves duplicadas, campos
   desconhecidos, tipos/enum inválidos e texto excessivo. Thoughts não entram na proposta.
   O backend valida a proposta integralmente por `validate_and_compose` da PR 1; os preços,
   franquias, checkout, consentimento, prontidão e handoff permanecem sob sua autoridade.
5. Se a proposta for inválida, há no máximo UMA segunda tentativa semântica. Somente instrução
   corretiva fixa e código governado; não realimenta resposta rejeitada ou texto de exceção.
   Falha de transporte usa a política limitada do adaptador; reserva explícita só em falha do
   provedor, nunca para contornar uma rejeição semântica. Duas propostas semânticas no máximo.
6. Se falhar, devolve esclarecimento seguro, contextual quando possível, sem alegar que enviou
   link, executou ação ou transferiu a conversa. O fallback também passa pela autoridade.
   Não repetir automaticamente a mesma pergunta após uma entrega comprovada.
7. A saída `FmCognitionResult` contém `GovernedResult`, quantidade de tentativas semânticas,
   tokens in/out acumulados (inclusive raciocínio e propostas rejeitadas), códigos de rejeição
   e indicação de fallback. Tokens não informados pelo provedor permanecem desconhecidos/zero
   segundo o contrato atual; não representam prova de custo zero. Não há persistência ou envio.

## Memória e contexto

A memória contextual v2 é uma projeção tipada, não fonte de autorização. O vínculo exige
versão correta, hash exato da mensagem anterior entregue, e idade entre zero e 24 horas.
A projeção não inclui hash, timestamp interno, identificadores arbitrários ou dados privados.
Sem vínculo, usa apenas histórico prévio entregue e mensagem atual. O lote inbound original
é conservado no backend, não substituído pelo texto redigido para o modelo. A resposta
governada contém a nova projeção a ser persistida atomicamente pelo chamador da PR 3.

## Critérios de aceite desta PR

- Interface explícita v2, sem substituição do contrato legado para tenants comuns/pilotos.
- Resposta natural do modelo, sem marcador de classificação FM_NEEDS/FM_UNKNOWN ou template
  determinístico pré-LLM no caminho v2; modelos simulados não comprovam semântica do Gemini real.
- Histórico, necessidades múltiplas, referência contextual, mudança de assunto, nome,
  catálogo, consentimento por entrega real, rejeições, retry limitado, fallback, custos.
- Propostas adversariais inválidas e ações indevidas bloqueadas pelo backend da PR 1.
- Testes unitários e de contrato com HTTP MockTransport, regressões anteriores preservadas;
  Ruff da mesma versão da CI, Mypy strict, CI PostgreSQL/Playwright e Web verdes.
- Nenhum merge/deploy antes de autorização separada. Revisão técnica independente no HEAD final.

## Obrigação explícita da PR 3/4 — não antecipada

- PR 3: integração canônica em seller.py e api/routes/web_chat.py, tenant institucional
  confirmado pelo backend; preservar opt-out, contato privado, gate de canal, limitação,
  propriedade humana, RLS, idempotência, outbox, custo e regras atuais dos demais tenants.
  Fornecer FAQs brutas para composição de preços (B-3), entrega efetiva do provedor para
  previous_bot/prior_bot_delivered (B-4), reconciliar slugs web e tenant (B-5).
  Persistir resultado apenas se governed.ok, com memória, auditoria, nome, outbox e consumo
  na transação canônica; não executar ação a partir do modelo. O chamador deve tratar
  opt-out/pedido humano explícito e gates antes da cognição; não depender da disponibilidade
  do modelo para esses controles. Sem evidência de entrega, jamais vincular consentimento.
- PR 4: avaliação Gemini real e WhatsApp real, paridade web, bateria semântica e certificação
  operacional. A CI sintética não prova a inteligência semântica ou disponibilidade do provedor.
- Gate 0: coleta e reconciliação read-only das 11 ofertas, persona, slugs, modelo e ai-check.
- B-6: dependências Web preexistentes em trilha própria, sem ampliação desta PR.
