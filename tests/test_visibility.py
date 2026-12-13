"""Tests for rb-visibility: bukvarix default, mutagen/keysso/arsenkin providers, cascade fallback, and CLI."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from rb_visibility import (
    ArsenkinProvider,
    BukvarixProvider,
    KeysSoProvider,
    MutagenProvider,
    ProviderAuthError,
    ProviderError,
    ProviderUnsupported,
    VisibilityClient,
    parse_providers,
)
from rb_visibility.core.errors import InvalidArguments
from tests.test_cli import invoke, invoke_json


class _FakeBukvarixBackend:
    def ping(self) -> bool:
        return True

    def site(self, domain: str, *, limit: int = 100) -> dict[str, Any]:
        return {"rows": [{"phrase": "купить диван", "position": 3, "broad": 12000, "exact": 1500}]}

    def competitors(self, domain: str, *, limit: int = 50) -> dict[str, Any]:
        return {"rows": [{"domain": "rival.ru", "shared": 420, "total": 9000}]}

    def search(self, query: str, *, limit: int = 100) -> dict[str, Any]:
        return {"rows": [{"phrase": f"{query} москва", "broad": 500, "exact": 90}]}


def _mutagen_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "mutagen.balance" in path:
            return httpx.Response(200, json={"balance": 28.5})
        if "mutagen.check_key.new" in path:
            return httpx.Response(200, json={"task_id": "12345", "status": "created"})
        if "mutagen.check_key.get" in path:
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "key": "ремонт квартир",
                    "strong": 4,
                    "wordstat": 8400,
                    "tails": 310,
                    "direct": {"spec": 120.5, "first": 45.0},
                    "vital": "",
                    "vital_site": "",
                },
            )
        if "mutagen.serp.report" in path:
            body = json.loads(request.content.decode("utf-8"))
            report = body.get("report", "")
            if report == "report_domain_info":
                return httpx.Response(200, json={"keywords_organic": 1500, "keywords_ppc": 80, "traffic": 4200, "pages": 120})
            if report == "report_domain_competitors":
                return httpx.Response(200, json=[{"domain": "mutagen-rival.ru", "cnt": 300, "it": 5000, "vis": 12.5}])
            if report.startswith("report_domain_advert"):
                return httpx.Response(200, json=[{"title": "Диваны со скидкой", "text": "Доставка за 1 день", "url": "https://example.ru/sale"}])
            if report in {"report_keywords_organic", "report_keywords_organic_up", "report_page_recommended_keywords", "report_keyword_tailings"}:
                return httpx.Response(200, json=[{"word": "диван угловой", "pos": 2, "url": "https://example.ru/catalog", "ws": 4500, "wsk": 620}])
        return httpx.Response(404, json={"error": "not found"})

    return httpx.MockTransport(handler)


def _keysso_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/domain_dashboard"):
            return httpx.Response(200, json={"it50": 2100, "adkeys": 45, "vis": 6100, "pagesinindex": 240})
        if path.endswith("/concurents"):
            return httpx.Response(200, json={"data": [{"name": "keysso-rival.ru", "cnt": 180, "it50": 4000, "vis": 8.4}]})
        return httpx.Response(200, json={"data": [{"word": "диван кожаный", "pos": 4, "url": "https://example.ru/leather", "ws": 2100, "wsk": 310, "avbid": 42.5}]})

    return httpx.MockTransport(handler)


def _arsenkin_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/set"):
            return httpx.Response(200, json={"task_id": 777})
        if path.endswith("/check"):
            return httpx.Response(200, json={"status": "done"})
        if path.endswith("/get"):
            return httpx.Response(200, json={"result": [{"phrase": "диван лофт", "position": 5, "ws": 900}]})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_parse_providers_validation() -> None:
    assert parse_providers(None) == ["bukvarix", "mutagen", "keysso", "arsenkin"]
    assert parse_providers("mutagen, keysso") == ["mutagen", "keysso"]
    assert parse_providers(["bukvarix"]) == ["bukvarix"]
    with pytest.raises(InvalidArguments):
        parse_providers("unknown_vendor")


def test_bukvarix_default_handles_domain_and_escalates_url_to_mutagen() -> None:
    buk = BukvarixProvider(backend=_FakeBukvarixBackend())
    mut = MutagenProvider(token="tok-mut", transport=_mutagen_transport(), poll_interval=0)
    ks = KeysSoProvider(token="tok-ks", transport=_keysso_transport())
    ars = ArsenkinProvider(token="tok-ars", transport=_arsenkin_transport(), poll_interval=0)

    client = VisibilityClient(instances={"bukvarix": buk, "mutagen": mut, "keysso": ks, "arsenkin": ars}, cache_ttl=0.0)

    # 1. Domain organic keywords -> answered by free bukvarix directly!
    dom_kw = client.domain_keywords("https://www.example.ru/")
    assert dom_kw.ok is True
    assert dom_kw.provider == "bukvarix"
    assert dom_kw.target == "example.ru"
    assert dom_kw.items[0]["norm_query"] == "купить диван"

    # 2. Domain competitors -> free bukvarix
    comp = client.domain_competitors("example.ru")
    assert comp.ok is True
    assert comp.provider == "bukvarix"
    assert comp.items[0]["norm_domain"] == "rival.ru"

    # 3. Keyword tails -> free bukvarix
    tails = client.keyword_tails("купить диван")
    assert tails.ok is True
    assert tails.provider == "bukvarix"

    # 4. Page-level keywords -> bukvarix unsupported -> seamlessly escalates to mutagen!
    page_kw = client.page_keywords("https://example.ru/catalog")
    assert page_kw.ok is True
    assert page_kw.provider == "mutagen"
    assert page_kw.tried[0].provider == "bukvarix"
    assert page_kw.tried[0].status == "unsupported"
    assert page_kw.tried[1].status == "ok"

    # 5. Domain dynamics (mode=up) -> bukvarix unsupported -> escalates to mutagen!
    up_kw = client.domain_keywords("example.ru", mode="up")
    assert up_kw.ok is True
    assert up_kw.provider == "mutagen"

    # 6. Domain ads & KD & missing page keywords -> mutagen
    ads = client.domain_ads("example.ru", active_only=True)
    assert ads.ok is True and ads.provider == "mutagen" and ads.items[0]["active"] is True

    kd = client.keyword_difficulty("ремонт квартир")
    assert kd.ok is True and kd.provider == "mutagen" and kd.data is not None and kd.data["score"] == 4.0

    missing = client.page_missing_keywords("https://example.ru/catalog")
    assert missing.ok is True and missing.provider == "mutagen"

    # 7. Balances across providers
    bals = client.balances(providers=["bukvarix", "mutagen", "keysso"])
    assert bals[0].unlimited is True and bals[0].ok is True
    assert bals[1].balance == 28.5 and bals[1].ok is True
    assert bals[2].ok is False


def test_keysso_and_arsenkin_direct_selection_and_cascade_fallback() -> None:
    ks = KeysSoProvider(token="tok-ks", transport=_keysso_transport())
    ars = ArsenkinProvider(token="tok-ars", transport=_arsenkin_transport(), poll_interval=0)
    mut_no_key = MutagenProvider(token=None)

    client = VisibilityClient(instances={"mutagen": mut_no_key, "keysso": ks, "arsenkin": ars}, cache_ttl=0.0)

    # Explicit keysso
    ov = client.domain_overview("example.ru", providers="keysso")
    assert ov.ok is True and ov.provider == "keysso" and ov.data is not None and ov.data["organic_keywords"] == 2100

    ks_comp = client.domain_competitors("example.ru", providers="keysso")
    assert ks_comp.ok is True and ks_comp.items[0]["norm_domain"] == "keysso-rival.ru"

    ks_tails = client.keyword_tails("диван", providers="keysso")
    assert ks_tails.ok is True and ks_tails.provider == "keysso"

    # Explicit arsenkin
    ars_page = client.page_keywords("https://example.ru/loft", providers="arsenkin")
    assert ars_page.ok is True and ars_page.provider == "arsenkin" and ars_page.items[0]["query"] == "диван лофт"

    ars_dom = client.domain_keywords("example.ru", providers="arsenkin")
    assert ars_dom.ok is True and ars_dom.provider == "arsenkin"

    # Cascade skips mutagen (missing key) -> succeeds on keysso
    casc = client.page_keywords("https://example.ru/leather", providers="mutagen,keysso,arsenkin")
    assert casc.ok is True
    assert casc.provider == "keysso"
    assert casc.tried[0].status == "auth_missing"


def test_provider_errors_never_leak_tokens() -> None:
    def fail_401(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad token"})

    mut = MutagenProvider(token="SUPER_SECRET_TOKEN_123", transport=httpx.MockTransport(fail_401))
    with pytest.raises(ProviderAuthError) as exc_info:
        mut.domain_overview("example.ru")
    assert "SUPER_SECRET_TOKEN_123" not in str(exc_info.value)

    def fail_500(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="server error")

    ks = KeysSoProvider(token="KS_SECRET", transport=httpx.MockTransport(fail_500))
    with pytest.raises(ProviderError):
        ks.domain_keywords("example.ru")

    with pytest.raises(ProviderUnsupported):
        ks.domain_keywords("example.ru", mode="lost")


def test_cli_all_commands_with_mocked_client(monkeypatch: pytest.MonkeyPatch) -> None:
    buk = BukvarixProvider(backend=_FakeBukvarixBackend())
    mut = MutagenProvider(token="tok-mut", transport=_mutagen_transport(), poll_interval=0)
    ks = KeysSoProvider(token="tok-ks", transport=_keysso_transport())
    ars = ArsenkinProvider(token="tok-ars", transport=_arsenkin_transport(), poll_interval=0)

    def _fake_client(*, providers: Any = None, **_kw: Any) -> VisibilityClient:
        return VisibilityClient(
            providers=providers,
            instances={"bukvarix": buk, "mutagen": mut, "keysso": ks, "arsenkin": ars},
            cache_ttl=0.0,
        )

    monkeypatch.setattr("rb_visibility.commands.query.VisibilityClient", _fake_client)

    for args in (
        ("domain-overview", "example.ru", "--provider", "mutagen"),
        ("domain-keywords", "example.ru"),
        ("domain-competitors", "example.ru"),
        ("domain-ads", "example.ru", "--provider", "mutagen"),
        ("page-keywords", "https://example.ru/catalog"),
        ("page-missing", "https://example.ru/catalog", "--provider", "mutagen"),
        ("keyword-tails", "купить диван"),
        ("keyword-difficulty", "ремонт квартир", "--provider", "mutagen"),
    ):
        code, payload = invoke_json(*args)
        assert code == 0, args
        assert payload["ok"] is True, args
        human = invoke(*args)
        assert human.exit_code == 0, args


def test_edge_cases_and_cascade_exhaustion(monkeypatch: pytest.MonkeyPatch) -> None:
    # Bukvarix non-Moscow region and missing backend
    buk = BukvarixProvider(backend=_FakeBukvarixBackend())
    with pytest.raises(ProviderUnsupported):
        buk.domain_keywords("example.ru", region="2")
    with pytest.raises(ProviderUnsupported):
        buk.domain_competitors("example.ru", region="2")
    with pytest.raises(ProviderUnsupported):
        buk.keyword_tails("диван", region="2")

    # Mutagen API error & empty/exhausted cascade
    def api_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": "quota exceeded"})

    mut_err = MutagenProvider(token="tok", transport=httpx.MockTransport(api_error), retry_delay=0.0)
    client = VisibilityClient(instances={"mutagen": mut_err}, cache_ttl=0.0)
    res_list = client.domain_keywords("example.ru", providers="mutagen")
    assert res_list.ok is False and res_list.tried[0].status == "error"
    res_item = client.domain_overview("example.ru", providers="mutagen")
    assert res_item.ok is False and res_item.tried[0].status == "error"
    assert mut_err.balance().ok is False

    # Empty result triggers cascade empty status
    def empty_resp(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    mut_empty = MutagenProvider(token="tok", transport=httpx.MockTransport(empty_resp), retry_delay=0.0)
    res_empty = VisibilityClient(instances={"mutagen": mut_empty}, cache_ttl=0.0).domain_keywords("example.ru", providers="mutagen")
    assert res_empty.ok is False and res_empty.tried[0].status == "empty"

    # Arsenkin unsupported mode, failed task, and dict-mapped result
    def ars_fail(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/set"):
            return httpx.Response(200, json={"task_id": 99})
        return httpx.Response(200, json={"status": "failed"})

    ars = ArsenkinProvider(token="tok", transport=httpx.MockTransport(ars_fail), poll_interval=0)
    with pytest.raises(ProviderUnsupported):
        ars.domain_keywords("example.ru", mode="ppc")
    with pytest.raises(ProviderError):
        ars.page_keywords("https://example.ru/a")

    assert ArsenkinProvider._extract_rows([{"phrase": "a"}]) == [{"phrase": "a"}]
    assert ArsenkinProvider._extract_rows({"result": {"rows": [{"phrase": "b"}]}}) == [{"phrase": "b"}]
    assert ArsenkinProvider._extract_rows({"result": {"https://a.ru": [{"phrase": "c"}]}}) == [{"phrase": "c"}]
    assert ArsenkinProvider._extract_rows("bad") == []

    # Bukvarix backend exception wraps as ProviderError
    class _BrokenBackend:
        def site(self, domain: str, *, limit: int = 100) -> dict[str, Any]:
            raise RuntimeError("ch down")

        def competitors(self, domain: str, *, limit: int = 50) -> dict[str, Any]:
            raise RuntimeError("ch down")

        def search(self, query: str, *, limit: int = 100) -> dict[str, Any]:
            raise RuntimeError("ch down")

    broken = BukvarixProvider(backend=_BrokenBackend())
    with pytest.raises(ProviderError):
        broken.domain_keywords("example.ru")
    with pytest.raises(ProviderError):
        broken.domain_competitors("example.ru")
    with pytest.raises(ProviderError):
        broken.keyword_tails("диван")
    with pytest.raises(ProviderUnsupported):
        broken.domain_competitors("example.ru", mode="ppc")

    # Mutagen invalid JSON + auth error string
    mut_bad_json = MutagenProvider(token="tok", transport=httpx.MockTransport(lambda _r: httpx.Response(200, text="not json")))
    with pytest.raises(ProviderError):
        mut_bad_json.domain_overview("example.ru")
    mut_auth_err = MutagenProvider(token="tok", transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"error": "invalid token"})))
    with pytest.raises(ProviderAuthError):
        mut_auth_err.domain_overview("example.ru")


def test_cli_balance_and_invalid_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MUTAGEN_API_KEY", raising=False)
    code, payload = invoke_json("balance", "--provider", "mutagen")
    assert code == 0
    assert payload["balances"][0]["provider"] == "mutagen"
    assert payload["balances"][0]["ok"] is False

    human_bal = invoke("balance", "--provider", "mutagen")
    assert human_bal.exit_code == 0
    assert "Visibility Provider Balances" in human_bal.stdout

    bad = invoke("domain-keywords", "example.ru", "--provider", "no_such", "--json")
    assert bad.exit_code == 2
