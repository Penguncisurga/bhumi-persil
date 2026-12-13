# -*- coding: utf-8 -*-
"""Tes otomatis untuk tile_server.py (tanpa jaringan/QGIS)."""
import io
import json
import os
import ssl
import sys
import time
import urllib.request
from pathlib import Path
from unittest import mock

import pytest

PKG_DIR = Path(__file__).resolve().parents[1] / "bhumi_persil"
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

import tile_server  # noqa: E402


PNG_DUMMY = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture(autouse=True)
def _mock_ssl_context(monkeypatch):
    monkeypatch.setattr(tile_server, "ssl_context", lambda: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))


def test_intermediate_ca_file_exists():
    assert os.path.isfile(tile_server.INTERMEDIATE_CA)


def test_tile_geometry_and_url():
    minx, miny, maxx, maxy = tile_server.tile_bbox(0, 0, 0)
    assert minx == pytest.approx(tile_server.WORLD_MIN)
    assert maxx == pytest.approx(tile_server.WORLD_MAX)
    assert miny == pytest.approx(tile_server.WORLD_MIN)
    assert maxy == pytest.approx(tile_server.WORLD_MAX)

    x, y = tile_server.lonlat_to_tile(110.42, -6.97, 15)
    assert 0 <= x < 2**15
    assert 0 <= y < 2**15

    url = tile_server.upstream_tile_url(15, x, y)
    assert "SERVICE=WMS" in url
    assert "LAYERS=bhumi_persil" in url
    assert "WIDTH=512" in url
    assert tile_server.looks_like_image("image/png", b"abc")
    assert tile_server.looks_like_image("application/octet-stream", PNG_DUMMY)
    assert not tile_server.looks_like_image("text/html", b"<html>err</html>")


def test_blank_tile_is_not_cached(tmp_path):
    svc = tile_server.TileService(
        cache_dir=str(tmp_path),
        is_blank=lambda data: data == b"\x89PNG\r\n\x1a\nBLANK",
    )
    blank_png = b"\x89PNG\r\n\x1a\nBLANK"
    with mock.patch.object(svc, "raw_get", return_value=(200, "image/png", blank_png)) as m_get:
        out1 = svc.get_tile(15, 10, 20)
        out2 = svc.get_tile(15, 10, 20)
    assert out1 == blank_png
    assert out2 == blank_png
    assert m_get.call_count == 2
    assert not os.path.exists(svc._cache_path(15, 10, 20))
    assert svc.stats["cache_hits"] == 0


def test_non_blank_tile_is_cached(tmp_path):
    svc = tile_server.TileService(
        cache_dir=str(tmp_path),
        is_blank=lambda _data: False,
    )
    with mock.patch.object(svc, "raw_get", return_value=(200, "image/png", PNG_DUMMY)) as m_get:
        out1 = svc.get_tile(15, 11, 22)
        out2 = svc.get_tile(15, 11, 22)
    assert out1 == PNG_DUMMY
    assert out2 == PNG_DUMMY
    assert m_get.call_count == 1
    assert os.path.exists(svc._cache_path(15, 11, 22))
    assert svc.stats["cache_hits"] == 1


def test_prune_cache_removes_only_expired(tmp_path):
    svc = tile_server.TileService(cache_dir=str(tmp_path), ttl_hours=24.0)
    old_file = Path(svc._cache_path(15, 1, 1))
    new_file = Path(svc._cache_path(15, 1, 2))
    old_file.parent.mkdir(parents=True, exist_ok=True)
    old_file.write_bytes(PNG_DUMMY)
    new_file.write_bytes(PNG_DUMMY)

    now = time.time()
    os.utime(old_file, (now - 25 * 3600, now - 25 * 3600))
    os.utime(new_file, (now - 60, now - 60))

    removed = svc.prune_cache()
    assert removed == 1
    assert not old_file.exists()
    assert new_file.exists()


def test_ssl_warning_fires_once(tmp_path):
    calls = []
    svc = tile_server.TileService(
        cache_dir=str(tmp_path),
        on_ssl_error=lambda: calls.append("ssl"),
    )
    svc._warn_ssl(RuntimeError("network timeout"))
    assert calls == []

    svc._warn_ssl(RuntimeError("[SSL: CERTIFICATE_VERIFY_FAILED] verify failed"))
    svc._warn_ssl(RuntimeError("[SSL: CERTIFICATE_VERIFY_FAILED] verify failed again"))
    assert calls == ["ssl"]


def test_403_cooldown_triggers_after_three_consecutive_blocks(tmp_path):
    blocked_calls = []
    svc = tile_server.TileService(
        cache_dir=str(tmp_path),
        on_blocked=lambda: blocked_calls.append("blocked"),
    )
    # 2x 403 lalu 200 -> reset counter, tidak memicu cooldown
    svc._track_block(403)
    svc._track_block(401)
    assert blocked_calls == []
    svc._track_block(200)
    assert svc._blocked == 0

    # 3x berturut-turut -> memicu cooldown dan callback
    svc._track_block(403)
    svc._track_block(403)
    svc._track_block(403)
    assert blocked_calls == ["blocked"]
    assert svc._cooldown_until > time.time()

    with pytest.raises(tile_server.UpstreamError, match="jeda"):
        svc.raw_get("https://example.invalid/tile")


def test_quiet_server_suppresses_client_gone_errors():
    srv = mock.MagicMock(spec=tile_server._QuietHTTPServer)
    for exc_cls in (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
        try:
            raise exc_cls("client disconnected")
        except exc_cls:
            with mock.patch("http.server.ThreadingHTTPServer.handle_error") as m_super:
                tile_server._QuietHTTPServer.handle_error(srv, None, ("127.0.0.1", 1234))
                m_super.assert_not_called()

    try:
        raise ValueError("unexpected")
    except ValueError:
        with mock.patch("http.server.ThreadingHTTPServer.handle_error") as m_super:
            tile_server._QuietHTTPServer.handle_error(srv, None, ("127.0.0.1", 1234))
            m_super.assert_called_once()


def test_http_server_endpoints(tmp_path):
    svc = tile_server.TileService(cache_dir=str(tmp_path), preferred_port=18765)
    port = svc.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        base = f"http://127.0.0.1:{port}"
        with opener.open(base + "/status", timeout=5) as r:
            assert r.status == 200
            data = json.loads(r.read().decode("utf-8"))
            assert data["port"] == port

        with mock.patch.object(svc, "get_tile", return_value=PNG_DUMMY):
            with opener.open(base + "/bhumi/15/10/20.png", timeout=5) as r:
                assert r.status == 200
                assert r.headers.get("Content-Type") == "image/png"
                assert r.read() == PNG_DUMMY

        with pytest.raises(urllib.error.HTTPError) as exc_zoom:
            opener.open(base + "/bhumi/20/0/0.png", timeout=5)
        assert exc_zoom.value.code == 404

        with pytest.raises(urllib.error.HTTPError) as exc_grid:
            opener.open(base + "/bhumi/2/99/99.png", timeout=5)
        assert exc_grid.value.code == 400
    finally:
        svc.stop()


def test_build_proxy_url_and_opener(tmp_path):
    assert tile_server.build_proxy_url(False, "HttpProxy", "10.0.0.1", 8080) is None
    assert tile_server.build_proxy_url("true", "Socks5Proxy", "10.0.0.1", 1080) is None
    assert tile_server.build_proxy_url("true", "HttpProxy", "", 8080) is None
    assert tile_server.build_proxy_url("true", "HttpProxy", "proxy.local", 8080) == "http://proxy.local:8080"
    assert (
        tile_server.build_proxy_url("true", "HttpCachingProxy", "proxy.local", 3128, "u@1", "p:2")
        == "http://u%401:p%3A2@proxy.local:3128"
    )

    svc = tile_server.TileService(cache_dir=str(tmp_path), proxy_url="http://proxy.local:8080")
    opener = svc._new_opener()
    proxy_handlers = [h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert len(proxy_handlers) == 1
    assert proxy_handlers[0].proxies == {
        "http": "http://proxy.local:8080",
        "https": "http://proxy.local:8080",
    }


def test_legend_url_cache_and_endpoint(tmp_path):
    url = tile_server.upstream_legend_url()
    assert "REQUEST=GetLegendGraphic" in url
    assert "LAYER=bhumi_persil" in url

    svc = tile_server.TileService(cache_dir=str(tmp_path), preferred_port=18775)
    with mock.patch.object(svc, "raw_get", return_value=(200, "image/png", PNG_DUMMY)) as m_get:
        assert svc.get_legend() == PNG_DUMMY
        assert svc.get_legend() == PNG_DUMMY
    assert m_get.call_count == 1

    port = svc.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/legend.png", timeout=5) as r:
            assert r.status == 200
            assert r.headers.get("Content-Type") == "image/png"
            assert r.read() == PNG_DUMMY
    finally:
        svc.stop()
