# Issue #159 — proteção de contatos pessoais

Política de interface: a lista padrão é comercial, inclusive para o proprietário. O modo pessoal é uma consulta explícita e exclusiva de owner. Admin pode marcar uma conversa comercial como pessoal; após a classificação não pode consultar, responder ou alterar essa conversa. Agent não pode classificar. Owner pode remover a classificação e devolver ao bot, com auditoria.

A autorização é feita nos endpoints e consultas, além da RLS multi-tenant já existente; não se trata de filtro puramente visual. O histórico é preservado. A área comercial exclui registros de recuperação associados a contatos classificados, inclusive agregados e CSV. Exportação/erasure LGPD de um contato pessoal exige owner; consulta não autorizada equivale a contato inexistente. A abertura de nova recuperação usa o bloqueio genérico para um contato pessoal.

Limites a certificar: cobertura de toda superfície de dados (incluindo pedidos comerciais preexistentes, captura diagnóstica e outros canais associados), refresh concorrente, testes reais owner/admin/agent e envio pendente. Não declarar fechamento da issue antes da matriz de cobertura e CI integrais. Não altera política de retenção legal nem cria delegação de acesso pessoal.
