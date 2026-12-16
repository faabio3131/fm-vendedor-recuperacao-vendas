# AtendeVendeIA — promoção governada por production

Adota o modelo pull de cinco minutos do Iron Fit, mantendo o executor Contabo
já certificado e a autorização explícita por SHA. Não altera outros SaaS.

## Operação

1. Merge na main não publica. A CI principal precisa aprovar o SHA atual.
2. O Diretor (faabio3131) dispara manualmente **Promote AtendeVendeIA production SHA**
   na main, com SHA, confirmação PROMOTE_ATENDEVENDEIA e aprovação expressa
   das migrations aditivas, se necessárias. Ambiente contabo-pilot e kill switch
   continuam obrigatórios. O workflow move production sem force push; não faz SSH.
3. O timer local consulta main e production a cada cinco minutos. Só aceita igualdade
   dos SHAs, quatro checks do provedor esperado e execução bem-sucedida do workflow
   de promoção pelo Diretor, para o SHA exato. A branch sozinha não é autorização.
   Se a listagem filtrada da API não comprovar a execução, o agendador lê
   até 100 execuções do mesmo workflow e reaplica todos os critérios locais.
   Sem uma promoção válida nesse conjunto, não publica.
4. O poller executa como fm_deploy, usando apenas o sudoers existente e o guard.
   Sem chaves novas, sem Docker direto e sem abrir porta. O transporte GitHub é
   HTTPS público com verificação TLS. Se privatizar, implementar credencial de leitura
   exclusiva e testar antes; indisponibilidade nega publicação.
5. Rejeita histórico divergente, migrações existentes alteradas/removidas e SQL
   destrutivo detectável. O executor repete gates, backup fresco, restauração
   isolada e RLS, preserva imagens anteriores e valida serviços. Não há restore
   automático sobre produção. Falha exige reconciliação, sem repetir o SHA.
6. O marcador attempt-SHA é persistente mesmo em falha; recovery-required bloqueia
   também SHAs posteriores até reconciliação do estado real pelo operador. Não apagar automaticamente. Parar timer não
   interrompe uma publicação em curso. O health externo e SOURCE_COMMIT são
   verificados; validação comercial real continua separada.

## Instalação (somente após CI, merge e autorização operacional)

- Instalar script root-owned 0755 em /usr/local/libexec/fm-atendevendeia-production-pull.sh
  e units root-owned 0644 em /etc/systemd/system. Preservar versões anteriores e SHA256.
- Conferir a identidade fm_deploy, sudoers e hashes dos executores existentes.
  Não criar permissões novas. Validar sintaxe e units com systemd-analyze verify.
- Criar /etc/fm-atendevendeia-pull-release root-owned 0755. O arquivo enabled,
  root-owned 0644, com conteúdo FM-PRODUCTION-PULL-ATIVO, é o kill switch local;
  deixar ausente até aprovação operacional e testes. Configurar proteção contra
  force push/deleção da branch production e limitar a promoção ao fluxo autorizado.
- Ativar timer somente quando a configuração de promoção estiver verificada;
  `systemctl enable --now fm-atendevendeia-production-pull.timer`.
  Conferir journal, próxima execução e ausência de publicação sem promoção.
- Não promover uma candidata não certificada, nem usar a instalação como bypass
  de bloqueios de segurança do canal operacional. A configuração manual continua
  disponível conforme AGENTS.md.

A análise SQL é conservadora, não um parser completo. Backups mantêm a exceção
preexistente de sessões. A publicação não equivale à certificação comercial.
