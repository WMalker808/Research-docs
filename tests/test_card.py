from app import card
from app.agents.art_director import PILLAR_PALETTE, _coerce_palette
from app.models import CardDesign, CardSpec, EditorialCopy, Layout, Pillar


def _spec(**overrides) -> CardSpec:
    copy = EditorialCopy(
        kicker="Climate crisis",
        headline="Arctic sea ice hits record summer low",
        standfirst="Scientists say the decline is faster than predicted.",
        emphasis_word="record summer low",
        attribution="Fiona Harvey",
    )
    design = CardDesign(
        pillar=Pillar.news,
        layout=Layout.standfirst,
        background="#052962",
        text_color="#ffffff",
        accent_color="#ffe500",
        rationale="News pillar.",
    )
    spec = CardSpec(copy=copy, design=design, source_url="https://www.theguardian.com/x")
    return spec.model_copy(update=overrides)


def test_render_applies_emphasis_and_palette():
    html = card.render_html(_spec())
    assert '<span class="accent">record summer low</span>' in html
    assert "#052962" in html
    assert "Fiona Harvey" in html


def test_emphasis_absent_word_is_ignored():
    spec = _spec()
    spec.copy.emphasis_word = "not in headline"
    assert 'class="accent"' not in card.render_html(spec)


def test_headline_is_escaped():
    spec = _spec()
    spec.copy.headline = "<script>alert(1)</script>"
    spec.copy.emphasis_word = None
    html = card.render_html(spec)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_quote_layout_falls_back_without_quote():
    spec = _spec()
    spec.design.layout = Layout.quote  # but pull_quote is None
    assert 'class="quote"' not in card.render_html(spec)


def test_quote_layout_used_when_quote_present():
    spec = _spec(pull_quote="It is worse than we feared")
    spec.design.layout = Layout.quote
    html = card.render_html(spec)
    assert 'class="quote"' in html
    assert "It is worse than we feared" in html


def test_headline_sizing_buckets():
    assert card._headline_size("a" * 30) == 104
    assert card._headline_size("a" * 70) == 76
    assert card._headline_size("a" * 200) == 54


def test_palette_coercion_forces_pillar_colours():
    # Agent returned off-brand colours; coercion snaps them back.
    design = CardDesign(
        pillar=Pillar.lifestyle,
        layout=Layout.standfirst,
        background="#000000",
        text_color="#000000",
        accent_color="#000000",
        rationale="x",
    )
    fixed = _coerce_palette(design)
    assert fixed.background == PILLAR_PALETTE[Pillar.lifestyle]["background"]
    assert fixed.accent_color == PILLAR_PALETTE[Pillar.lifestyle]["accent_color"]
