"""Sign-in modes (server/auth.py) and the audio port's token."""
from unittest import mock

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

import config
from server import auth


def req(headers=None, peer="10.0.0.5", path="/api/me", match=None, query=""):
    t = mock.Mock()
    t.get_extra_info.side_effect = lambda k, d=None: (peer, 40000) if k == "peername" else d
    r = make_mocked_request("GET", path + (f"?{query}" if query else ""), headers=headers or {}, transport=t,
                            match_info=match or {})
    return r


@pytest.fixture
def mode(monkeypatch, rs):
    def set_(m, trusted=""):
        monkeypatch.setattr(auth, "MODE", m)
        monkeypatch.setattr(auth, "TRUSTED", [__import__("ipaddress").ip_network(x) for x in trusted.split(",") if x])
    return set_


def test_none_mode_is_always_the_owner_and_ignores_the_header(mode):
    mode("none")
    assert auth.identify(req()) == ("tester", None)
    assert auth.identify(req({"Remote-User": "mallory"})) == ("tester", None)


def test_proxy_mode_trusts_the_header_only_from_the_proxy(mode):
    mode("proxy", "10.0.0.0/24")
    assert auth.identify(req({"Remote-User": "Alice", "Remote-Name": "Alice A."})) == ("alice", "Alice A.")
    with pytest.raises(web.HTTPForbidden):
        auth.identify(req({"Remote-User": "alice"}, peer="192.0.2.9"))
    with pytest.raises(web.HTTPUnauthorized):
        auth.identify(req())                                    # from the proxy but without a user


def test_install_files_need_no_user():
    """Installing the app fetches these without a signed-in user (issue seen behind Authelia: "no Remote-User")."""
    assert {"/manifest.webmanifest", "/icon-192.png", "/icon-512.png", "/sw.js"} <= auth.OPEN_PATHS
    assert not {"/", "/api/me", "/stream/x"} & auth.OPEN_PATHS


def test_proxy_mode_rejects_odd_user_names(mode):
    mode("proxy", "10.0.0.5/32")
    with pytest.raises(web.HTTPBadRequest):
        auth.identify(req({"Remote-User": "a:b/c"}))


def test_proxy_mode_needs_trusted_networks(mode):
    mode("proxy")
    with pytest.raises(SystemExit):
        auth.check_config()
    mode("proxy", "172.16.0.0/12")
    assert auth.check_config() is None


def test_dev_mode_warns_and_keeps_the_old_behaviour(mode):
    mode("dev")
    assert "development" in auth.check_config()
    assert auth.identify(req(peer="192.0.2.9"))[0] == "tester"
    assert auth.identify(req({"Remote-User": "bob"}, peer="192.0.2.9"))[0] == "bob"


def test_unknown_mode_refuses_to_start(mode):
    mode("open")
    with pytest.raises(SystemExit):
        auth.check_config()


def test_stream_token(rs, monkeypatch):
    monkeypatch.setattr(auth, "_KEY", {})
    k = auth.stream_key()
    assert k == auth.stream_key() and len(k) == 32              # made once, kept
    vid = "abcdefghijk"
    good = config.stream_token(k, vid)
    auth.check_stream_token(req(path=f"/stream/{vid}", match={"vid": vid}, query=f"t={good}"))
    for q in ("", "t=nope", "t=" + config.stream_token(k, "otherVideo1")):
        with pytest.raises(web.HTTPForbidden):
            auth.check_stream_token(req(path=f"/stream/{vid}", match={"vid": vid}, query=q))


# ---------- requests from other sites (check_request) ----------

def browser(method="POST", host="192.168.1.20:8090", origin=None, ctype="application/json", body=b"{}", peer="10.0.0.5",
            headers=None):
    h = {"Host": host, **({"Origin": origin} if origin else {}), **(headers or {})}
    if body is not None:
        h["Content-Type"] = ctype
        h["Content-Length"] = str(len(body))
    t = mock.Mock()
    t.get_extra_info.side_effect = lambda k, d=None: (peer, 40000) if k == "peername" else d
    return make_mocked_request(method, "/api/event", headers=h, transport=t)


def test_the_page_itself_may_change_things(mode):
    mode("none")
    auth.check_request(browser(origin="http://192.168.1.20:8090"))
    auth.check_request(browser(host="nas.local:80", origin="http://nas.local"))  # default port left out of Origin


def test_another_sites_page_may_not(mode):
    mode("none")
    for o in ("https://evil.example", "null", "http://192.168.1.20:9999"):
        with pytest.raises(web.HTTPForbidden):
            auth.check_request(browser(origin=o))


def test_not_a_browser_page_is_allowed_but_must_send_json(mode):
    mode("none")
    auth.check_request(browser())                                         # curl, the routines service
    with pytest.raises(web.HTTPUnsupportedMediaType):
        auth.check_request(browser(ctype="text/plain"))                   # what another site's form can send
    with pytest.raises(web.HTTPUnsupportedMediaType):
        auth.check_request(browser(ctype="application/x-www-form-urlencoded", origin="http://192.168.1.20:8090"))
    auth.check_request(browser(method="POST", body=None))                 # no body (next, pause): fine
    auth.check_request(browser(method="GET", origin="https://evil.example", body=None))   # reading: CORS's job


def test_dns_rebinding_without_sign_in(mode, monkeypatch):
    mode("none")
    for host in ("192.168.1.20:8090", "localhost:8090", "[::1]:8090", "nas.local", "nas:8090"):
        auth.check_request(browser(method="GET", host=host, body=None))
    with pytest.raises(web.HTTPForbidden) as e:
        auth.check_request(browser(method="GET", host="rebind.evil.example", body=None))
    assert "KASSETTO_HOSTS=rebind.evil.example" in e.value.text
    monkeypatch.setattr(auth, "HOSTS", {"music.home.example"})
    auth.check_request(browser(method="GET", host="music.home.example", body=None))
    auth.check_request(browser(host="music.home.example", origin="https://music.home.example"))


def test_behind_a_proxy(mode):
    mode("proxy", "10.0.0.0/24")
    auth.check_request(browser(host="music.example.org", origin="https://music.example.org"))   # any name: the proxy's
    # the proxy passed another Host but says what the browser used
    auth.check_request(browser(host="kassetto:8090", origin="https://music.example.org",
                               headers={"X-Forwarded-Host": "music.example.org"}))
    with pytest.raises(web.HTTPForbidden):                                # from someone who isn't the proxy: not trusted
        auth.check_request(browser(host="kassetto:8090", origin="https://music.example.org", peer="192.0.2.9",
                                   headers={"X-Forwarded-Host": "music.example.org"}))
