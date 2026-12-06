# AnaClara institucional — autoridade comercial V1

## Escopo

A autoridade versionada `fm-commercial-2026-12-05.1` é aplicada exclusivamente ao
tenant institucional FM identificado pela configuração existente e pelo portfólio
registrado. Não altera a operação de assinantes independentes, piloto restrito,
demo ou outros SaaS. Nenhum acesso em runtime aos repositórios de origem.

## Contrato

- `commercial_authority.py` registra fatos, fonte (repositório, SHA, caminho),
  estado e limites. Evidência interna não equivale a liberação comercial.
- Qualificação por segmento e necessidade; atendimento horizontal não é
  apresentado como gestão especializada. Não prometer integrações, prazos,
  orçamento, economia tributária, pagamento ou resultados não confirmados.
- Preços e links permanecem no catálogo canônico, com os gates existentes.
  NFCore e Kordena continuam informativos; nenhuma liberação de checkout.
- Distinguir pedido de atendente virtual para o negócio de pedido de humano.
  A avaliação de desenvolvimento exige pedido explícito ou confirmação
  inequívoca da oferta imediatamente anterior, registrada e enviada.
- A consulta gera motivo de transferência no inbox, confirmação sem compromisso
  comercial e auditoria transacional. Não cria contrato, cobrança ou agenda.
- Migration 0031 aditiva: projeção JSONB limitada a 8 KiB na conversa, com
  RLS existente, IDs de capacidades, segmento, tipo de decisão e referência
  à mensagem. Não duplica texto de cliente nem cria tabela paralela.
- A resposta do modelo não constitui autoridade para capacidades da FM.
  Quando nenhuma regra fundamentada responde, usar qualificação segura.
  Essa opção conservadora pode exigir esclarecimento em perguntas inéditas.

## Gates de aceite

| Gate | Evidência |
|---|---|
| Autoridade e limites | testes de fatos, fonte, estado e segmentos |
| Consentimento | recusa, oferta não enviada, contexto vencido e aceite válido |
| Persistência e isolamento | PostgreSQL 16 real isolado, RLS, auditoria e idempotência |
| Regressão | catálogo, rate limit, opt-out, transferência e demais testes da CI |
| Web | motivo legível no inbox, typecheck, lint, build e Playwright |
| Release | CI integral do SHA, aprovação do Diretor, CI pós-merge, backup e restore isolado antes de migration/deploy |

A construção e a CI não provam publicação ou envio real. A migration e o deploy
de produção exigem autorização específica do Diretor conforme AGENTS.md.
