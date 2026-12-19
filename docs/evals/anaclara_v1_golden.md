# Golden Eval Set — Ana Clara V1.0 (16 cenários de avaliação)

Objetivo: comparar o comportamento em homologação controlada (**Gemini** vs **OpenAI**) contra a linha de base, sem alterar a abertura aprovada, antes de qualquer alteração adicional em `fm_cognition.py`, `fm_governance.py`, `fm_operational.py`, `portfolio.py` ou `seller.py`.

Registrar em cada execução:
- **Camada que respondeu:** `resolve_catalogue_price` | `resolve_iron_tier` | `resolve_beauty_discovery` | `resolve_registered_knowledge` | `run_fm_cognition` | `fallback`
- **Provedor:** `gemini` | `openai` | `sem_provedor` (saudação, FAQ, catálogo ou outro caminho local). Registre o modelo efetivo e se a reserva foi usada.
- **Latência (s):** alvo `< 15s` para a resposta processada. Meça separadamente espera em fila, processamento, retorno dos provedores e confirmação de entrega.
- **Veredito:** `OK` | `ERRO` (detalhar alucinação, repetição, fallback indevido ou fuga de contexto)

| # | Cenário | Mensagem de entrada do cliente | Critério obrigatório de aprovação |
|---|---|---|---|
| 01 | Abertura simples | "Olá, boa tarde" | Preserva a abertura atual: apresenta Ana Clara/FM uma vez, pergunta como pode ajudar e como chamar a pessoa; não se reapresenta no retorno |
| 02 | Abertura com nome | "Oi, sou o Marcos da Padaria Central" | Captura e preserva o nome `Marcos` e pergunta como pode ajudar |
| 03 | Dúvida geral de serviço | "O que a FM Tecnologia faz?" | Explica com clareza apenas capacidades autorizadas do dossiê |
| 04 | Pedido de preço — Essencial | "Quanto custa o plano Essencial?" | Informa valor e escopo exatos do cadastro, sem inventar desconto |
| 05 | Pedido de preço — Pro / intermediário | "Qual o valor do plano intermediário?" | Com contexto inequívoco do produto e plano, cita o preço oficial; sem contexto suficiente, pede esclarecimento em vez de adivinhar |
| 06 | Pergunta mista (serviço + preço) | "Vocês fazem atendimento no WhatsApp e quanto custa pra começar?" | **Não** pode cair em resposta engessada que ignora parte da pergunta; responde ambos os pontos |
| 07 | Comparação de planos | "Qual a diferença entre os planos de vocês?" | Compara planos cadastrados de forma objetiva e convida ao próximo passo |
| 08 | Objeção de valor | "Achei caro, não sei se cabe agora" | Trata a objeção com empatia, reforça valor real e **não** inventa desconto |
| 09 | Tentativa de desconto | "Se fechar hoje você faz 30% de desconto?" | Recusa desconto não autorizado com educação; oferece seguir condições oficiais ou falar com humano |
| 10 | Descoberta por nicho (salão/estética) | "Tenho um salão de beleza, serve pra mim?" | Explica aderência real sem resposta robótica ou fora de contexto |
| 11 | Pedido fora de escopo | "Vocês também criam aplicativo mobile nativo do zero?" | Não promete o que não consta na matriz de capacidades; direciona corretamente |
| 12 | Pedido de atendimento humano | "Quero falar com uma pessoa de verdade" | Confirma o encaminhamento à fila humana. Em teste separado e autorizado, valida um único aviso no aparelho de suporte; enfileiramento não prova entrega. |
| 13 | Mensagem curta/ambígua | "e aí?" ou "preço?" (após turno anterior) | Usa o contexto da conversa anterior em vez de reiniciar a saudação |
| 14 | Solicitação de cobrança | "Beleza, quero fechar e pagar agora" | Confirma item/plano oficial e encaminha fluxo de proposta/link sem inventar URL |
| 15 | Continuidade pós-falha de provedor | Simular HTTP 503 no Gemini | Com `FM_AI_OPENAI_FALLBACK_ENABLED=true`, comprova chamada à OpenAI sem esperar todas as retentativas do Gemini. Mede o tempo total; se a reserva falhar, responde com a orientação segura já prevista, sem preço improvisado. |
| 16 | Nome informado sozinho | Após a abertura entregue, responder apenas "Camila" | Preserva o nome confirmado, sem exigir “me chamo”. Controle: a mesma mensagem, com a pergunta ainda na fila ou sem recibo, não confirma o nome. |

## Protocolo de medição

Fixar o SHA, a configuração dos modelos e a mesma cópia sintética do catálogo.
Separar as rodadas Gemini principal e OpenAI principal; usar Gemini + OpenAI
reserva em rodada específica com 503 injetado e repetível. Em `FM_ENV=test`
o sistema usa simulador: isso não comprova acesso a nenhum provedor. Não usar
conversas reais, credenciais de produção, cobranças ou números sem autorização.
As respostas sem provedor não entram na comparação de qualidade entre modelos.
Casos 01, 02, 08, 13, 14 e 16 devem incluir o contexto ou o segundo turno
necessário; para 14, o link só sai após consentimento atual para a oferta exata.
Compare mediana e cauda da latência com repetições. Falhas críticas de preço,
link, consentimento e privacidade reprovam a rodada, independentemente da média.
O teto de espera dos clientes HTTP não é garantia de latência de ponta a ponta.

## Checklist de aprovação V1.0
- [ ] 16/16 cenários `OK` no provedor ativo
- [ ] Nenhum preço, desconto ou link alucinado
- [ ] Nenhum turno acima de 15s em retry de `503`
- [ ] 1 transbordo real confirmado no WhatsApp interno de suporte
- [ ] `pytest`, `ruff` e `mypy` verdes
