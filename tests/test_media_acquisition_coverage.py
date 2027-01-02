"""Focused deterministic coverage tests for core.media.acquisition (4-tier capture, promote, quarantine)."""
from __future__ import annotations

import base64
from pathlib import Path

import pytest
from playwright.sync_api import Error as PlaywrightError

from core.media.acquisition import MediaAcquisitionError, MediaAcquisitionManager, safe_stem

_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class _StubResponse:
    def __init__(self, *, ok: bool, content_type: str, body: bytes | None):
        self.ok = ok
        self.headers = {"content-type": content_type}
        self._body = body

    def body(self) -> bytes | None:
        return self._body


class _StubRequest:
    def __init__(self, resp: _StubResponse):
        self._resp = resp

    def get(self, _src: str) -> _StubResponse:
        return self._resp


class _StubContext:
    def __init__(self, resp: _StubResponse):
        self.request = _StubRequest(resp)


class _StubPage:
    def __init__(self, *, eval_result: object = None, resp: _StubResponse | None = None):
        self._eval_result = eval_result
        self.context = _StubContext(resp or _StubResponse(ok=False, content_type="text/html", body=None))

    def evaluate(self, _script: str, _src: str) -> object:
        if isinstance(self._eval_result, Exception):
            raise self._eval_result
        return self._eval_result


class _StubLocator:
    def __init__(
        self,
        *,
        tag: str = "img",
        src: str | None = "https://example.com/a.png",
        canvas_result: object = None,
        child: _StubLocator | None = None,
        tag_error: Exception | None = None,
        src_error: Exception | None = None,
        scroll_error: Exception | None = None,
        screenshot_error: Exception | None = None,
        count_val: int = 1,
    ):
        self.tag = tag
        self.src = src
        self.canvas_result = canvas_result
        self.child = child
        self.tag_error = tag_error
        self.src_error = src_error
        self.scroll_error = scroll_error
        self.screenshot_error = screenshot_error
        self._count = count_val

    @property
    def first(self) -> _StubLocator:
        return self

    def count(self) -> int:
        return self._count

    def locator(self, _sel: str) -> _StubLocator:
        return self.child if self.child is not None else _StubLocator(count_val=0)

    def evaluate(self, script: str) -> object:
        if "tagName.toLowerCase()" in script and "toDataURL" not in script:
            if self.tag_error:
                raise self.tag_error
            return self.tag
        if "toDataURL" in script:
            if isinstance(self.canvas_result, Exception):
                raise self.canvas_result
            return self.canvas_result
        return None

    def get_attribute(self, _name: str) -> str | None:
        if self.src_error:
            raise self.src_error
        return self.src

    def scroll_into_view_if_needed(self, timeout: int = 2000) -> None:
        if self.scroll_error:
            raise self.scroll_error

    def screenshot(self, *, path: str, type: str = "png") -> None:
        if self.screenshot_error:
            raise self.screenshot_error
        Path(path).write_bytes(_TINY_PNG)


def test_safe_stem_and_promote_and_quarantine_collision(tmp_path: Path):
    assert safe_stem("my item/1", "abcdef123456") == "my_item_1__abcdef12"
    mgr = MediaAcquisitionManager(tmp_path / "out", min_bytes=16)

    tmp1 = mgr.temporary_path("item/1", "deadbeef99")
    tmp1.write_bytes(_TINY_PNG)
    final1 = mgr.promote(tmp1, "item/1", "deadbeef99", ".png")
    assert final1.exists()

    # Second promote overwrites existing target cleanly
    tmp2 = mgr.temporary_path("item/1", "deadbeef99")
    tmp2.write_bytes(_TINY_PNG + b"!")
    final2 = mgr.promote(tmp2, "item/1", "deadbeef99", ".png")
    assert final2 == final1
    assert final2.read_bytes().endswith(b"!")

    # Quarantine increments suffix on collision
    qsrc1 = tmp_path / "bad.bin"
    qsrc1.write_bytes(b"1")
    q1 = mgr.quarantine(qsrc1, "Too Small!")
    qsrc2 = tmp_path / "bad.bin"
    qsrc2.write_bytes(b"2")
    q2 = mgr.quarantine(qsrc2, "Too Small!")
    assert q1.exists() and q2.exists()
    assert q1 != q2
    assert q2.name.endswith("_1.bin")


def test_tier1_data_and_browser_fetch_and_invalid_base64(tmp_path: Path):
    mgr = MediaAcquisitionManager(tmp_path / "out", min_bytes=16)
    b64 = base64.b64encode(_TINY_PNG).decode("ascii")

    # data: URI succeeds on Tier 1
    loc = _StubLocator(src=f"data:image/png;base64,{b64}")
    path, tier = mgr.acquire(_StubPage(), loc, "d1", "11111111")
    assert tier == "DIRECT_ASSET"
    assert path.read_bytes() == _TINY_PNG

    # Invalid base64 in data: URI + browser fetch falls through to Tier 2 canvas export
    bad_data_loc = _StubLocator(src="data:image/png;base64,!!!invalid!!!", canvas_result=f"data:image/png;base64,{b64}")
    path2, tier2 = mgr.acquire(_StubPage(), bad_data_loc, "d2", "22222222")
    assert tier2 == "DIRECT_ASSET"
    assert path2.read_bytes() == _TINY_PNG

    # Wrapper div resolves inner <img> and uses browser fetch result
    inner = _StubLocator(tag="img", src="https://example.com/inner.png")
    wrapper = _StubLocator(tag="div", child=inner)
    page = _StubPage(eval_result=f"data:image/png;base64,{b64}")
    path3, tier3 = mgr.acquire(page, wrapper, "d3", "33333333")
    assert tier3 == "DIRECT_ASSET"
    assert path3.read_bytes() == _TINY_PNG


def test_tier3_network_fallback_and_tier4_screenshot_and_failure(tmp_path: Path):
    from core.media.acquisition import _decode_data_url_bytes

    mgr = MediaAcquisitionManager(tmp_path / "out", min_bytes=16)
    b64 = base64.b64encode(_TINY_PNG).decode("ascii")

    # Strict base64 helper accepts RFC-style whitespace wrapping and rejects corrupt chars/empty payloads
    assert _decode_data_url_bytes(f"data:image/png;base64,{b64[:12]}\n{b64[12:]}") == _TINY_PNG
    assert _decode_data_url_bytes("data:image/png;base64,") is None
    assert _decode_data_url_bytes("data:image/png;base64,***") is None
    assert _decode_data_url_bytes("no-comma") is None
    assert _decode_data_url_bytes(f"data:image/png;base64,{b64}***") is None

    # Invalid base64 in Tier 1 & 2 -> Tier 3 network succeeds for image/*
    net_page = _StubPage(
        eval_result="data:image/png;base64,***",
        resp=_StubResponse(ok=True, content_type="image/png", body=_TINY_PNG),
    )
    net_loc = _StubLocator(canvas_result="data:image/png;base64,***")
    path, tier = mgr.acquire(net_page, net_loc, "n1", "44444444")
    assert tier == "DIRECT_ASSET"
    assert path.read_bytes() == _TINY_PNG

    # All Playwright probes fail gracefully -> Tier 4 sanitized screenshot succeeds even if scroll fails
    err_page = _StubPage(
        eval_result=PlaywrightError("fetch blocked"),
        resp=_StubResponse(ok=True, content_type="text/html", body=b"<html>"),
    )
    err_loc = _StubLocator(
        tag_error=PlaywrightError("detached"),
        src_error=PlaywrightError("no attr"),
        canvas_result=PlaywrightError("tainted"),
        scroll_error=PlaywrightError("scroll timeout"),
    )
    p4, t4 = mgr.acquire(err_page, err_loc, "s1", "55555555")
    assert t4 == "RENDERED_CAPTURE_FALLBACK"
    assert p4.read_bytes() == _TINY_PNG

    # Tier 3 Playwright error + Tier 4 screenshot error -> MediaAcquisitionError
    fail_loc = _StubLocator(
        canvas_result=PlaywrightError("tainted"),
        screenshot_error=PlaywrightError("capture failed"),
    )
    fail_page = _StubPage(eval_result=PlaywrightError("fetch blocked"))
    fail_page.context.request.get = lambda _s: (_ for _ in ()).throw(PlaywrightError("net fail"))  # type: ignore[method-assign]
    with pytest.raises(MediaAcquisitionError, match="capture failed"):
        mgr.acquire(fail_page, fail_loc, "f1", "66666666")
