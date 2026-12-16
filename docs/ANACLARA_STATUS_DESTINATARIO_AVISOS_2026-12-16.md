# Ana Clara: estado do destinatário de avisos

Base: `f0be265b5ea3100814da82346ce0e9a6560ca96d`. A tela anterior confundia
ausência de cadastro e destinatário salvo que perdeu elegibilidade. A consulta
restrita agora distingue cadastro salvo, elegibilidade e janela de resposta.

| Estado | Exibição |
|---|---|
| Sem cadastro | Nenhum número cadastrado |
| Salvo, não elegível | Número cadastrado, mas indisponível para avisos; sem máscara |
| Salvo, elegível | Número mascarado e janela aberta ou fechada |

A configuração indisponível pode ser removida pelo mesmo controle existente.
Não muda o consentimento, isolamento de empresa, algoritmo de envio ou esquema
do banco. Salvar ou consultar não envia WhatsApp. Validar a CI da candidata
antes de integrar; a entrega real precisa de comprovação separada.

Evidência local sintética: API com PostgreSQL isolado 11/11; Chromium em
desktop, tablet e celular 6/6, com endpoint de configuração simulado.
Ruff, mypy do módulo, typecheck e lint sem erros. Sem publicação.
