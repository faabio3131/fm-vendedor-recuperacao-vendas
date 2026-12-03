# AnaClara — correção complementar de retomada (03/12/2026)

Candidata baseada em e13f6322. Evidência operacional: mensagens recentes permaneceram em conversas human sem temporizador; uma devolução foi seguida de novo aviso de transferência. O diagnóstico do código revela detector por substring e reprocessamento de entrada antiga em devoluções legadas. Não é possível provar o motivo individual do aviso apenas pela captura.

- Classificador passa a reconhecer intenção explícita e comandos, não simples ocorrência de pessoa, responsável ou gerente. Preserva pedidos reais e demais gates.
- Devolução explícita de conversa human em WhatsApp com Evolution conectado passa a iniciar uma nova rodada: mensagens anteriores permanecem no histórico, mas não são reenfileiradas; envios humanos pendentes impedem retomada. Nenhuma liberação em massa, nenhum bypass de opt-out, limites ou controles por tenant. Uma nova mensagem após a retomada continua elegível.
- A alteração não modifica a política de resposta determinística fora do piloto autorizado, não altera o limite de respostas e não reabre automaticamente bloqueios técnicos legados. Essas são frentes distintas e permanecem pendentes.
- Nenhum dado real incluído. CI e autorização de merge/deploy para esta candidata pendentes; nenhum restart, migration ou modificação na produção.
