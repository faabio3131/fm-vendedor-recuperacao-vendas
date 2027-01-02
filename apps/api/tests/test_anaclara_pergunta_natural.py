"""A Ana Clara pede para a equipe avaliar com palavras naturais, sem frase obrigatória."""

from __future__ import annotations

import pytest

from fm_seller.ai.fm_governance import _dev_question


@pytest.mark.parametrize(
    "text",
    [
        "Quer que a nossa equipe dê uma olhada nisso?",
        "Posso pedir para o time analisar essa parte da produção?",
        "Controle de produção ainda não fazemos. Quer conversar com a equipe sobre isso?",
        "Você autoriza uma avaliação de desenvolvimento para essa parte?",
        "Que tal eu passar esse ponto para a equipe avaliar?",
    ],
)
def test_natural_requests_for_the_team_are_accepted(text: str) -> None:
    assert _dev_question(text)


@pytest.mark.parametrize(
    "text",
    [
        "Quer que eu envie o link?",
        "Qual plano faz mais sentido para começar?",
        "A equipe avalia essa parte. Quantos pedidos você recebe por dia?",
        "Vou levar isso para a equipe.",
    ],
)
def test_other_questions_do_not_open_a_consultation(text: str) -> None:
    assert not _dev_question(text)
