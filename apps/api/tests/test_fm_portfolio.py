from fm_seller.ai.portfolio import (
    checkout_allowed,
    enabled,
    portfolio_reply,
    select_knowledge,
    select_product,
)


def test_portfolio_selects_current_product_and_uses_history() -> None:
    assert select_product("Quanto custa?", ["Quero saber do NFCore"]) == "NFCore"
    assert select_product("E Kordena?", ["Quero saber do NFCore"]) == "Kordena"
    assert select_product("Tem outros produtos?", ["NFCore"]) is None
    assert select_product("Compare NFCore e Kordena", ["Iron Fit"]) is None


def test_knowledge_partition_is_not_limited_to_oldest_forty() -> None:
    items = (
        ("FAQ anterior", "AtendeVendeIA"),
        *tuple((f"FMPORTFOLIO:Kordena | Pergunta {i}", "Kordena") for i in range(55)),
        ("FMPORTFOLIO:NFCore | Teste grátis?", "NFCore"),
        ("FMPORTFOLIO:FM | Quem somos?", "FM"),
        ("FMPORTFOLIO:Iron Fit Core | Teste?", "Iron Fit"),
    )
    assert enabled(items)
    assert not enabled(items[:1])
    assert select_knowledge(items, "NFCore") == (
        ("Teste grátis?", "NFCore"),
        ("Quem somos?", "FM"),
    )
    assert select_knowledge(items, "AtendeVendeIA") == (
        ("FAQ anterior", "AtendeVendeIA"),
        ("Quem somos?", "FM"),
    )


def test_only_cakto_for_released_products() -> None:
    offer = {
        "name": "AtendeVendeIA Teste",
        "price_cents": 100,
        "payment_url": "https://pay.cakto.com.br/synthetic",
    }
    assert checkout_allowed(offer)
    for url in (
        "https://wa.me/000",
        "https://pay.cakto.com.br.evil.invalid/test",
        "https://pay.cakto.com.br@evil.invalid/test",
        "http://pay.cakto.com.br/test",
        "https://pay.cakto.com.br/",
    ):
        assert not checkout_allowed({**offer, "payment_url": url})
    for product in ("NFCore", "Kordena"):
        assert not checkout_allowed({**offer, "category": f"FMPORTFOLIO:{product}"})
        for question in ("Quero contratar", "Quero comprar", "Manda o link", "Posso pagar?"):
            answer = portfolio_reply(question, product, [offer]) or ""
            assert "não está disponível para contratação" in answer
            assert "https://" not in answer
        price = portfolio_reply(
            "Quanto custa?",
            product,
            [offer],
            [("Planos e valores cadastrados", "R$ 3,00 mensais")],
        )
        assert price is not None and "R$ 3,00" in price
    assert "R$ 1,00" in (portfolio_reply("Quanto custa?", "AtendeVendeIA", [offer]) or "")
    assert "Qual produto" in (portfolio_reply("Quero contratar", None, [offer]) or "")
    assert "Iron Fit Core" in (portfolio_reply("Quais são os produtos?", None, [offer]) or "")


def test_no_checkout_from_another_product_and_functional_payment_question() -> None:
    offer = {
        "name": "AtendeVendeIA Teste",
        "price_cents": 100,
        "payment_url": "https://pay.cakto.com.br/synthetic",
    }
    answer = portfolio_reply("Quero comprar", "Iron Fit Core", [offer]) or ""
    assert "Ainda não tenho um link" in answer
    assert portfolio_reply("Como funciona o pagamento de pedidos?", "Kordena", []) is None
