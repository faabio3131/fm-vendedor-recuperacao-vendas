# Ana Clara: suporte interno separado da fila de clientes

Base: `be6239e02a2e52ac29497b34b542ddbfe71fca61`, PR #184 já publicada.
O cadastro antigo exigia que o WhatsApp do suporte estivesse em atendimento humano.
A fila é para clientes: o titular salva o número autorizado na área restrita,
sem entrada anterior e sem nenhum envio no ato do cadastro. O contato de
transporte fica fora da fila enquanto configurado e não aciona a IA.
A equipe envia “ativar avisos” ao WhatsApp da empresa para abrir a janela de resposta.
A entrada do destinatário é tratada como interna, sem armazenar seu conteúdo,
sem gerar pedido de atendimento e com deduplicação e opt-out preservados.

Os pedidos de terceiros continuam indo à fila. O aviso usa a fila de envio
existente, sem conteúdo do cliente. A janela de resposta é exigida ao enfileirar
e ao despachar. Continuam valendo o consentimento registrado pelo titular, a
separação por empresa, as exclusões de contatos pessoais, o descadastro,
a conexão habilitada, a recusa de envio fora do piloto e a exigência de link
HTTPS. Não há mudança de esquema, provedor ou credencial.

Aceite interno: cadastrar o suporte sem conversa de cliente; abrir janela sem
gerar atendimento; confirmar aviso único no envio simulado ao separar os dois
números; comprovar opt-out e ausência de acesso pelo painel de conversas.
Aceite real segue separado: confirmar um único aviso no aparelho de suporte,
sem dados de cliente, com link para a fila autenticada. Sem deploy nesta etapa.

## Complemento à versão integrada da PR #185

Base desta candidata: `e6f703ea152f13c863bda00e497bea3cbb48c83c`.
Ao cadastrar o WhatsApp interno, mensagens já pendentes deixam de participar
do vendedor e áudios pendentes deixam de ir à transcrição. O cadastro e a
retirada do trabalho pendente usam a mesma trava da conversa; o vendedor
também confere o destinatário após obter a trava, caso já tenha separado
aquele trabalho. A troca de configuração não apaga o histórico comercial.

Os avisos internos usam comandos de texto: **ativar avisos** abre a janela;
**SAIR** cancela. Não há renovação de janela nem transcrição automática para
áudios internos. A área restrita informa essa regra e continua permitindo
desativar o destino. O WhatsApp dos clientes mantém o fluxo de áudio existente.

Testar com PostgreSQL isolado e mensagens sintéticas: cadastrar sobre texto e
áudio pendentes, garantir que o desvio para suporte não ocorre e que nenhuma
resposta é enfileirada, depois descadastrar e confirmar que o trabalho antigo
não volta. Verificar que áudio interno não abre a janela e que o texto de
ativação e descadastro continuam funcionando. Testar a instrução no painel em
desktop, tablet e celular. CI e um envio real ao aparelho de suporte são
evidências separadas. Sem alteração de esquema ou deploy.

## Contato pessoal pode ser destinatário sem virar cliente

Base: `0b50d5e7b4a2fa4a17e414a05ffd2219eade4d46`. O teste real encontrou
um destino autorizado marcado como pessoal. A marcação continua intacta:
não libera caixa de entrada, mensagens ordinárias, recuperação, transcrição
nem acesso ao histórico pela IA. A exceção se limita ao aviso operacional,
para o número exato autorizado na área restrita e com canal habilitado.

Para o contato pessoal, a janela usa só o comprovante do comando de texto
“ativar avisos”, sem guardar o conteúdo nem o ID original do provedor. A
janela não usa conversas privadas anteriores, e áudio não a abre. “SAIR” e
a desativação no painel continuam bloqueando novos envios, preservadas as
demais regras de consentimento, isolamento por empresa, pausa manual e piloto.
Sem mudança de esquema. A entrega real continua sendo um aceite separado.
