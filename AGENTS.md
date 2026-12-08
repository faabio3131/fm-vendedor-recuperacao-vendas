# AGENTS.md — fm-vendedor-recuperacao-vendas

Produto da FM Tecnologia. Autoridade final: Fábio (Diretor Executivo).

## Regras obrigatórias

1. **Web First, uma só construção.** Nada de versão local ou mobile para migrar depois
   (política "FM Technology Web-First SaaS Engineering Policy"). Mudança aqui exige ADR.
2. **Nada de segredo no repositório**: tokens, chaves, senhas, certificados, dados reais de cliente.
   Exemplos e testes usam dados sintéticos. `.env` fica fora do git.
3. **Cliente novo não muda código.** Credenciais, ofertas, mensagens e horários são dados
   configurados pelo cliente na central de conexões e no painel.
4. **Isolamento por cliente em toda tabela com dado de cliente**: `tenant_id`, RLS forçada, teste de
   isolamento. O app conecta com o papel `fm_app` (sem bypass). Modo `system` só para rotinas
   de plataforma, nunca em rota de usuário.
5. **A IA propõe, o sistema decide.** Preço, desconto, prazo e link de pagamento vêm do cadastro do
   cliente, nunca do texto do modelo. A IA nunca recebe token ou credencial.
6. **Nunca declarar sucesso sem verificação.** Conexão só vira "conectada" depois de teste real;
   sem adaptador real, o resultado é "não confirmada". Estado de envio vem do provedor, não da intenção.
7. **Provedores de canais governados.** WhatsApp pode usar **Meta Cloud API oficial ou Evolution API**
   por adaptadores próprios na mesma aplicação (ADR-0006); Messenger e Instagram continuam via APIs
   oficiais da Meta. Não misturar as identidades, credenciais ou webhooks dos provedores, nem criar
   um segundo motor de conversas/recuperação, persistência ou autenticação. **Evolution autorizada
   arquiteturalmente não significa envio habilitado.** Para **AtendeVendeIA**, o Diretor escolheu
   explicitamente **Evolution API + WhatsApp Web/Baileys por QR Code** em 20/10/2026;
   **não confundir com VendeAtendeIA**. A escolha da modalidade não dispensa avaliação dos
   termos e riscos de bloqueio/desconexão, nem autoriza ativação comercial sem certificação.
   Exigir vínculo por tenant e instância, sessão recuperável, conexão verificada, autenticação
   dos webhooks, consentimento, opt-out, idempotência, auditoria, testes reais e revogação;
   em falhas de autenticação ou escopo, negar por padrão.
8. **Preços de provedores são dado versionado com data**, não constante no código.
9. **Evidência antes de "concluído".** Ruff, mypy strict e pytest passando, CI verde, riscos
   residuais registrados. Teste simulado não prova integração real.
10. Nenhum merge ou promoção para produção dispensa aprovação do Fábio. A execução pull agendada só é permitida após autorização explícita do SHA pelo workflow de promoção certificado.

## Continuidade e documentação obrigatórias (2026-12-08)

- Antes de retomar a AnaClara, conferir HEAD, base, árvore e CI das PRs no GitHub.
  A fonte única do estado, dos gates e da ordem de execução da PR4 é
  `docs/ANACLARA_CERTIFICATION_PR4.md`; `docs/CONTINUIDADE.md` orienta a retomada.
  Preservar documentos de etapas anteriores como histórico, sem apresentá-los como estado atual.
- Cada bloco funcional deve atualizar a matriz, cronograma, evidências, pendências e próxima
  ação na mesma candidata. Registrar SHA de referência, workflow, data, escopo do teste
  (sintético, staging ou real) e limitações. Não atribuir CI de um SHA a outro.
  Mudança apenas documental também cria novo HEAD; confirmar sua CI antes de solicitar merge.
- Publicar checkpoints pequenos e seguros na branch autorizada, sem force push,
  preservando trabalhos concorrentes. Não deixar alterações exclusivamente em ambiente
  temporário. Se push não for possível, preservar patch/bundle sanitizado em destino privado
  autorizado e registrar como recuperar. Confirmar no GitHub o SHA recebido.
- Atualizar o índice de continuidade e o registro de pendências quando houver mudança
  relevante; não duplicar cronogramas ou sobrescrever pareceres e evidências históricas.
  Não incluir links privados, dados pessoais ou segredos no repositório público.
- Nenhuma regra de documentação substitui os gates técnicos, auditoria independente,
  aprovação do Diretor ou autorização específica para produção.

## Escopo do trabalho

Este repositório é o único autorizado para o agente. Alterar outros repositórios exige autorização
expressa do Fábio.


## Release Web / Contabo — regra de continuidade (2026-10-22)

- A publicação Contabo mantém o workflow manual `Contabo pilot release (governed)`. O modelo pull de cinco minutos, após instalação e ativação governadas, exige promoção manual de SHA via `Promote AtendeVendeIA production SHA`, quatro gates, prova do workflow autorizado e igualdade entre main e production; **merge/CI verde sozinho NÃO executa deploy**.
- Usar somente o HEAD atual da `main`, quatro gates verdes, confirmação explícita do Diretor e autorização específica **tanto para migration real quanto para deploy real**.
- Exigir ambiente GitHub `contabo-pilot`, segredo de habilitação deliberada, host key SSH fixada e identidade exclusiva de deploy (sem reutilizar a chave administrativa root).
- Antes de alterar PostgreSQL, executar backup novo, validar leitura e **restaurar em banco isolado**, conferindo a versão e RLS. Não usar restore automático do banco de produção.
- Preservar PostgreSQL/volumes, NPM, Evolution e seus bancos, chaves, tenant, números e integrações. Atualizar apenas Web, API e Worker no escopo aprovado.
- **Visibilidade temporária: repositório público para construção e testes.** A mudança para **privado** ocorrerá SOMENTE depois de finalizar todos os testes reais internos da FM e verificar no GitHub que CI, workflow de release e integração Cloudflare funcionam com repositório privado, com aprovação humana específica. Não alterar a visibilidade automaticamente.
