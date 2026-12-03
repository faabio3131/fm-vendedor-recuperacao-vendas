# Retomada de atendimento manual da FM — candidata 03/12/2026

Escopo: atendente institucional legada, sem alterar o Command ou o SaaS comercial em construção. A indisponibilidade global depende de diagnóstico do runtime real; este patch trata a pausa persistente por conversa.

- Resposta manual no painel Evolution e evento móvel autenticado recente (Android/iOS), sem ID já conhecido ou envio pendente/ambíguo, podem estabelecer pausa por conversa. Evento de chamada não altera a conexão.
- Temporizador configurável por tenant, 15 min por padrão, faixa 1–240. Retomada apenas de pausa criada por esse mecanismo, com IA habilitada, sem opt-out, sem envio humano pendente e sem exclusão pessoal. Nenhuma resposta antiga é liberada automaticamente.
- Contatos pessoais já presentes na caixa podem ser marcados individualmente e listados com filtro. Apenas dono/admin pode excluir ou liberar. Sem cadastro prévio de telefones antes do primeiro contato neste bloco. Resposta manual continua possível, respeitando opt-out e janela. Mensagem própria externa guarda marcador mínimo, sem seu conteúdo.
- Transferências de segurança e conversas humanas legadas não são reativadas automaticamente. Webhooks sem origem móvel comprovada, mídia de saída e eventos ambíguos não são inferidos como ação humana. Validar formato real do provedor antes de ativar.
- Cancelamento de fila e rechecagem de envio são por conversa. Requisição já entregue ao provedor antes da pausa não é revogável; requer teste de corrida com transporte. Áudio pendente da conversa pausada não é liberado depois.
- Migration 0029 aditiva. CI, backup/restore, autorização específica para migration e deploy e verificação real preservados. Nenhuma alteração de produção, flags, QR ou Evolution nesta candidata.
