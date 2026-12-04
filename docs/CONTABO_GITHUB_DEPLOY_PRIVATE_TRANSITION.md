# FM Tecnologia — GitHub Actions → Contabo (piloto interno)

**CURRENT em 22/10/2026:** este documento configura um caminho de publicação
candidato. Criar o workflow no GitHub **não** é configurar credenciais reais,
certificar deploy no servidor ou autorizar migration. Não executar no servidor
antes de aprovação específica do Diretor.

## Preparação única (fora do código)

1. Em **Settings → Environments**, criar `contabo-pilot`. Habilitar
   **Required reviewers / Fábio**, quando disponível no plano GitHub, e
   restringir deployments à branch `main`. Se a proteção não estiver
   disponível após privatização, manter a confirmação explícita no despacho e
   uma aprovação operacional independente.
2. Configurar no ambiente GitHub, nunca em arquivo ou chat:
   - *Variables:* `CONTABO_DEPLOY_HOST` (IP/nome real já conferido),
     `CONTABO_DEPLOY_USER` (usuário dedicado e **não-root**).
   - *Secrets:* `CONTABO_DEPLOY_SSH_KEY` (chave privada dedicada nova),
     `CONTABO_SSH_KNOWN_HOSTS` (host key obtida por canal confiável e conferida),
     `CONTABO_DEPLOY_ENABLED` com o valor `FM-PILOTO-ATIVO` apenas
     depois do inventário e aprovação humana.
3. Criar uma chave SSH **nova e exclusiva para o workflow** e uma conta
   `fm_deploy`, sem ingresso no grupo Docker nem acesso ao `.env` ou à árvore
   de dados. A chave `contabo_admin_ed25519` do computador **não é** a
   chave do workflow; nunca fazer upload dela ao GitHub.
4. Instalar na Contabo um comando **protegido e de propriedade root**:
   `/usr/local/sbin/fm-contabo-deploy`, baseado em
   `scripts/ops/contabo_release_guard.sh`, e seu executor root-owned em
   `/usr/local/libexec/fm-atendevendeia-pilot-release.sh`.
   Em sudoers permitir somente essa entrada, sem `sudo su`, sem Docker direto
   e sem permitir que `fm_deploy` modifique qualquer um dos scripts.
   O comando protegido aceita apenas `inspect`, `stage`, `backup-restore` e `deploy` com
   parâmetros rigidamente validados; o pacote deve ter SHA256 esperado.
   A instalação do executor com poderes de root exige revisão e autorização
   específica. **Não modificar a Evolution ou o NPM.**
5. Preservar fora do Git o `/home/SaaS/atendevendeia/.env`. Não trocar
   NPM, Evolution, certificados ou banco por outro conjunto de serviços.

## Operação

Abrir **Actions → Contabo pilot release (governed) → Run workflow**.

- **Inspect:** informar o SHA de 40 caracteres do HEAD da `main`,
  `FM-ATENDEVENDEIA-<SHA>`; apenas lê commit, containers e última migration.
- **Backup-restore:** operação manual separada, SHA atual certificado e
  `director_approved=true` apenas com autorização de backup/restauração.
  Não recebe pacote, não executa migration, build ou troca de serviços.
  Usa o mesmo lock do deploy, SQL embutido no executor root-owned e a mesma
  rotina RLS-safe; valida PostgreSQL e baseline no banco isolado, remove
  somente esse banco e registra SHA256 do dump em marcador protegido por SHA.
  Repetição com evidência válida não cria outro backup. Evidência divergente
  ou dump órfão exige reconciliação do operador; nunca apagar automaticamente.
  A exceção RLS de sessões permanece: linhas de sessões não são recuperadas.
  O backup separado não substitui o backup fresco exigido pelo deploy.
- **Deploy:** requer autorização específica para migration e publicação e
  `director_approved=true`. A aprovação de backup não equivale à de deploy.
- O workflow exige quatro checks verdes do mesmo SHA: `api`, `web`, `e2e`
  e `Cloudflare Pages`. Transfere o pacote `git archive` ao comando protegido
  via SSH autenticado, sem conceder shell privilegiado à identidade; funciona
  mesmo se o repositório estiver **privado** e a instalação não tiver `.git`.
- No servidor o script verifica a instalação e o esquema canônicos, gera
  novo dump RLS-safe, restaura em banco isolado e valida RLS antes de
  construir e atualizar a aplicação. Para mudanças desconhecidas de schema,
  nega a publicação. Não executa bootstrap, `compose down` ou
  restauração automática do banco de produção.
- Imagens de rollback e árvore anterior são preservadas. Se os checks
  pós-publicação falharem, é necessária atuação humana governada;
  **migrations não possuem rollback automático seguro**.
- Os backups do script são **locais**; exigir também evidência do
  procedimento offsite cifrado e da recuperação operacional antes de
  considerar prontidão de produção comercial.

## Permanecer público e depois privatizar

**Não colocar o repositório privado agora.** Concluir primeiro piloto com a
própria FM: login, tenant, WhatsApp real, IA real, links oficiais, quota trial,
worker, restore e monitoramento. Antes de alterar visibilidade, comprovar que:
`actions/checkout` no privado, as credenciais/ambiente do deploy, integração
GitHub–Cloudflare Pages e as permissões de colaboradores continuam válidas.
Somente então pedir aprovação específica e mudar **Settings → General →
Danger Zone → Change repository visibility → Private**, verificando CI
e publicação depois da troca. O SaaS no domínio público pode permanecer
acessível mesmo com código privado.

**Status deste bloco:** construção e certificação de workflow em PR; ambiente,
credenciais, acesso de deploy e ativação aguardam operação autorizada.

### Atualização do executor protegido

Após merge e CI da candidata, o operador administrativo autorizado deve instalar
os dois scripts root-owned em conjunto, preservando cópias anteriores e SHA256,
validando bash -n, proprietário root e ausência de escrita pelo usuário de deploy.
Conferir sudoers com visudo e manter a mesma entrada restrita; não ampliar grupos,
permissões ou acesso ao Docker. Não executar o novo modo antes dessa instalação.
A instalação privilegiada exige autorização específica, conforme item 4.
