from fm_seller.ai.portfolio import (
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
    )
    assert select_knowledge(items, "NFCore") == (
        ("Teste grátis?", "NFCore"),
        ("Quem somos?", "FM"),
    )
    assert select_knowledge(items, "AtendeVendeIA") == (
        ("FAQ anterior", "AtendeVendeIA"),
        ("Quem somos?", "FM"),
    )


def test_assisted_sale_and_authoritative_prices() -> None:
    offers = [
        {"name": "AtendeVendeIA Teste", "price_cents": 100},
        {"name": "Plano A", "category": "FMPORTFOLIO:Iron Fit Core", "price_cents": 200},
        {"name": "Plano B", "category": "FMPORTFOLIO:NFCore", "price_cents": 300},
        {"name": "Plano C", "category": "FMPORTFOLIO:Kordena", "price_cents": 400},
    ]
    assert not enabled(offers[:1])
    assert enabled(offers)
    assert "R$ 3,00" in (portfolio_reply("Quanto custa?", "NFCore", offers) or "")
    assert "Não há checkout" in (portfolio_reply("Quero contratar", "NFCore", offers) or "")
    assert "Qual produto" in (portfolio_reply("Quero contratar", None, offers) or "")
    assert "Iron Fit Core" in (portfolio_reply("Quais são os produtos?", None, offers) or "")
