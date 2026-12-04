# FM — projeção local do portfólio (candidata)

A configuração de WhatsApp da FM tem três ofertas e uma base própria de perguntas.
Os sites possuem bases comerciais distintas. A solução proposta é copiar somente dados
comerciais públicos revisados para o tenant institucional do WhatsApp, com categoria
FMPORTFOLIO:<produto> nas ofertas especializadas e prefixo
FMPORTFOLIO:<produto> | nas perguntas; FM identifica as perguntas institucionais.
Não há leitura de dados de terceiros em rotas nem alteração de RLS.

A ativação depende da identidade FM já configurada, canal WhatsApp e presença dos quatro
produtos. Sem a projeção local, o comportamento anterior é preservado. Os sites não mudam.
Os três planos AtendeVendeIA existentes permanecem canônicos para respostas especializadas.
NFCore e Kordena são contratação assistida: não converter contato em checkout.
Command não entra sem fonte comercial validada.

Pendências: CI integral, testes de integração do worker em PostgreSQL e regressão dos chats,
revisão da qualidade/atualidade das informações e links na origem, procedimento de importação
auditável com backup novo e restauração isolada, autorização específica de merge/deploy e
teste WhatsApp. Nenhum dado real ou segredo foi incluído nesta candidata. Nenhuma alteração
em produção foi realizada.

## Decisão comercial do proprietário — 03/12/2026

Somente AtendeVendeIA e Iron Fit Core podem vender no WhatsApp, com links HTTPS
cadastrados no host exato pay.cakto.com.br. NFCore e Kordena são informativos
até nova autorização expressa. Não oferecer contratação assistida alternativa.
Não importar ofertas ativas nem links de pagamento/contato desses dois produtos.
Projetar preços informativos em uma FAQ por produto com pergunta
FMPORTFOLIO:<produto> | Planos e valores cadastrados, sem URL e sem promessa
de contratação. Manter todas as outras FAQs revisadas. A ativação depende dos
quatro grupos de conhecimento local, não de ofertas dos produtos bloqueados.
A regra nova prevalece sobre qualquer referência histórica a contratação nos sites.
