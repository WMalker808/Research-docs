import pytest

from app.guardian import GuardianError, _content_id_from_url


def test_content_id_from_full_url():
    url = "https://www.theguardian.com/world/2026/jun/24/some-article-slug"
    assert _content_id_from_url(url) == "world/2026/jun/24/some-article-slug"


def test_content_id_without_scheme():
    url = "www.theguardian.com/football/2026/jun/24/match-report"
    assert _content_id_from_url(url) == "football/2026/jun/24/match-report"


def test_rejects_non_guardian_url():
    with pytest.raises(GuardianError):
        _content_id_from_url("https://example.com/some/article")


def test_rejects_bare_homepage():
    with pytest.raises(GuardianError):
        _content_id_from_url("https://www.theguardian.com/")
