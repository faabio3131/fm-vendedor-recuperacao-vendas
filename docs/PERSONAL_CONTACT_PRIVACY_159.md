# Issue #159 — proteção de contatos pessoais

Política de interface: a lista padrão é comercial, inclusive para o proprietário. O modo pessoal é uma consulta explícita e exclusiva de owner. Admin pode marcar uma conversa comercial como pessoal; após a classificação não pode consultar, responder ou alterar essa conversa. Agent não pode classificar. Owner pode remover a classificação e devolver ao bot, com auditoria.

A autorização é feita nos endpoints e consultas, além da RLS multi-tenant já existente; não se trata de filtro puramente visual. O histórico é preservado. A área comercial exclui registros de recuperação associados a contatos classificados, inclusive agregados e CSV. Exportação/erasure LGPD de um contato pessoal exige owner; consulta não autorizada equivale a contato inexistente. A abertura de nova recuperação usa o bloqueio genérico para um contato pessoal.

Limites a certificar: cobertura de toda superfície de dados (incluindo pedidos comerciais preexistentes, captura diagnóstica e outros canais associados), refresh concorrente, testes reais owner/admin/agent e envio pendente. Não declarar fechamento da issue antes da matriz de cobertura e CI integrais. Não altera política de retenção legal nem cria delegação de acesso pessoal.

## Complemento de segurança

A classificação protege conversas que compartilham o mesmo contact_id. O painel descarta respostas assíncronas superadas; o worker e outbox consultam a classificação por contato. Chamadas externas já iniciadas não podem ser desfeitas por classificação posterior. A delegação permanece fora da política até definição explícita.

Capturas diagnósticas ficam restritas ao proprietário: payloads arbitrários não garantem identificação segura. Pedidos de identidade correspondente ficam preservados para proprietário e conciliação interna, sem acesso da equipe. Testes sintéticos abrangem relatórios/CSV e pedidos, além do seletor do proprietário.

## Revisão de 05/12/2026 — decisão do proprietário
A política anterior de visualização particular pelo owner é substituída: nenhuma listagem, detalhe ou resposta operacional particular, mesmo pelo owner; novas mensagens e mídia não são persistidas após classificação, inclusive marcador de resposta manual do dispositivo. Histórico anterior permanece bloqueado, não apagado. Não reabrir pelo endpoint comercial. Reversão futura exige área restrita e regra explícita de tratamento do histórico. Integrações e contas de recebimento exigem autenticação adicional, com dados operacionais limitados à confirmação de pagamento. Este commit é a primeira unidade; não liberar antes da proteção adicional e regressões completas.
