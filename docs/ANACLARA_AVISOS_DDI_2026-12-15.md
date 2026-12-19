# Ana Clara: DDI nos avisos de atendimento

Base: `5188f5e8bb31330d3244be3a5e6cc73a72d53d85`.

O `+55` era apenas um exemplo e desaparecia ao digitar. A nova interface preenche o prefixo de verdade e completa o DDI ao receber DDD e número nacionais sem `+`. A entrada internacional explícita continua disponível. API, banco, consentimento e envio não mudaram.

Aceite local: 3/3 no Chromium (desktop, tablet e celular), com a rota de configuração simulada. A regressão cobre DDI preenchido, número incompleto, entrada nacional, internacional, consentimento, máscara e desativação. Typecheck passou; lint não teve erros.

Próximos gates: CI da candidata, aprovação específica para merge e publicação e comprovação separada do aviso no WhatsApp real.
