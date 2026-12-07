# AnaClara institucional — PR 3/4

Base certificada: 5922bac91835427f94265befdecaf4a9031636f9 (PR #170).
Gate 0 NO-GO. Construção e homologação sintéticas; não autoriza merge, deploy, migration real, tráfego real nem PR 4.

## Fluxo e fronteiras

O motor cognitivo v2 é chamado no fluxo canônico do vendedor, depois de resolver tenant e conversa e aplicar as restrições operacionais. O tenant institucional é o UUID configurado em pilot_greeting_tenant_id, não um nome, domínio ou texto recebido. Somente WhatsApp Evolution institucional e Web Chat institucional fm entram no novo fluxo. O contato piloto e os demais tenants/canais mantêm o comportamento legado. A flag FM_INSTITUTIONAL_COGNITION_V2_ENABLED permanece false por padrão.

O backend lê o catálogo ativo, FAQ e planos governados no escopo RLS do tenant. A resposta final, ação e memória passam pelos controles das PRs 1 e 2. O lote original de mensagens é preservado. Pedido humano explícito independe da disponibilidade do modelo. A transação canônica serializa a conversa, registra uso, resposta, correlação de entradas, memória, auditoria e nome confirmado; rollback impede publicação parcial. Os tokens informados pelas chamadas efetivamente realizadas são somados, inclusive propostas rejeitadas e fallback. O débito de respostas respeita o limite do plano. Não há garantia de cobrança externa exatamente uma vez se a transação local falhar após o provedor cobrar.

A migration 0033 é aditiva: correlation fm_response_id, FK composta tenant/conversa/ID e índice parcial. A FK impede correlação entre conversas ou tenants. RLS e as permissões existentes continuam obrigatórias. Não executar em produção sem autorização posterior.

A memória de consentimento só é reutilizada se a resposta exata estiver correlacionada, corresponder ao hash e tiver prova de entrega. WhatsApp exige delivered/read e identificador do provedor; queued, sending, sent, failed ou uncertain não bastam. Revogação e tomada de atendimento humano limpam a memória v2. O outbox revalida respostas v2 no envio: mensagem superada, novo inbound, status humano incompatível, supressão, contato privado, plano, IA desativada, canal e janela bloqueiam o envio. Checkout exige oferta BRL Cakto ativa e preço/nome idênticos ao renderizado. Não se altera o transporte real nem se dispara envio de teste externo.

## Contrato Web Chat institucional

POST /v1/web/chat: site=fm, session_id=UUIDv4, message, request_id=UUID opcional estável por turno, ack_reply_id=UUID opcional da última resposta efetivamente recebida. O Origin precisa constar da configuração institucional. O mapeamento fm precisa coincidir com o tenant canônico, sem alias duplicado. A resposta inclui reply, handoff e reply_id quando aplicável. O cliente deve manter o request_id ao repetir a mesma requisição e só enviar ack_reply_id depois de receber a resposta correspondente. IDs de outra sessão, resposta antiga ou confirmação ausente não autorizam consentimento implícito. Uma repetição com texto divergente recebe 409. Resposta comercial antiga não é reapresentada automaticamente. O endpoint não devolve a última resposta por aproximação quando não produz uma nova. Trial web institucional permanece bloqueado até reconciliação do contrato operacional.

Os widgets publicados em outros repositórios não foram alterados. A adoção do protocolo de recibo nesses clientes e a validação em navegador/WhatsApp reais são obrigações da etapa de certificação, sujeitas a autorização específica. Sem recibo do cliente web, o sistema falha fechado para consentimento implícito. Os testes deste repositório exercitam a API e o transporte simulado, não comprovam entrega real.

## Certificação e liberação

Validar testes de atomicidade, RLS, isolamento de tenants, revogação, deduplicação concorrente, consentimento, catálogo, fallback, contabilidade de uso e cercas do outbox. Exigir CI oficial API/PostgreSQL, Web, E2E e Cloudflare Pages. Depois, auditoria independente do SHA candidato. Preservar PR #150 e production. Gate 0 exige reconciliação read-only das ofertas, persona, slugs, conexões e configuração do modelo; PR 4 comprovará Gemini e WhatsApp reais. Manutenção B-6 permanece separada.


## Reauditoria R2 — reconciliação da R1

- AUD-PR3-001: recibo e replay são separados. Recibo tardio, exato e correlacionado pode comprovar entrega se não houver saída posterior; um inbound intermediário invalida a memória vinculada. O recibo nunca ressuscita autorização comercial. Recusa, intervenção humana, supressão, privacidade e replay antigo continuam bloqueados.
- AUD-PR3-002: validação adicional de canal e URL Evolution não vazia na fronteira do turno. Settings continua sendo a autoridade da validação HTTPS.
- AUD-PR3-003: confirmação e retry idempotente do handoff atual são permitidos somente com correlação e motivo governado coincidentes. Não contornar suspensão, opt-out, privacidade ou pausa. O modelo não volta a responder após o handoff.
- Isolamento: claim de conversa e inbound inclui tenant explícito, além da RLS.
- Financeiro: exceção no modelo reserva preserva tokens já reportados pelo primário. Tentativas cognitivas contam mesmo com erro; a franquia continua contando respostas de IA bem-sucedidas, não tentativas ou fallback determinístico. Tokens não informados pelo provedor não são estimados; cobrança externa exatamente uma vez continua fora da atomicidade PostgreSQL.
- Recuperação: respostas v2 correlacionadas exigem delivered/read e oferta ativa Cakto BRL com nome, preço e link exatos antes de abrir acompanhamento. O legado mantém sua política de envio confirmado. O webhook de compra continua sendo a autoridade financeira.
- AUD-PR3-004/B-6: npm registrou vulnerabilidade crítica e seis moderadas na R1. Triagem específica do lockfile e relatório npm audit ainda exigidos; não declarar segurança pela CI verde. Nenhuma ativação ou promoção autorizada.

Testes novos cobrem recibo tardio sem consentimento, transferência humana com retry e ACK, canal/URL inválidos, preservação de custo na falha da reserva e recuperação somente após entrega com oferta vigente. A aprovação independente R2 é obrigatória para o novo SHA.
