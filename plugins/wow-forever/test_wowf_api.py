"""The Battle.net client: token handling, realmless paths, 404/403, and the
last-good cache. No network: a fake session answers."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wowf_api as api  # noqa: E402


class Cache:
    def __init__(self):
        self.data = {}

    def get(self, key, max_age=300):
        return self.data.get(key)

    def set(self, key, value, ttl=None):
        self.data[key] = value


class Resp:
    def __init__(self, status, body=None):
        self.status_code = status
        self._body = body or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Session:
    def __init__(self, routes):
        self.routes = routes
        self.headers = {}
        self.calls = []

    def post(self, url, **kw):
        self.calls.append(("POST", url))
        return Resp(200, {"access_token": "tok", "expires_in": 3600})  # nosec B105 - fake token for the test double

    def get(self, url, params=None, headers=None, **kw):
        self.calls.append(("GET", url, params.get("namespace")))
        for suffix, resp in self.routes.items():
            if url.endswith(suffix):
                return resp() if callable(resp) else resp
        return Resp(404)

    def close(self):
        pass


def client(routes):
    return api.BattleNetClient(Cache(), None, "wow-forever", "id", "secret", "us", 5, Session(routes))


def test_realmless_path_and_namespace():
    assert api.BattleNetClient.character_path("Thrak", "Ironhide") == "/profile/wow/character/thrak-ironhide"
    c = client({"/thrak-ironhide": Resp(200, {"name": "Thrak", "surname": "Ironhide", "level": 60})})
    out = c.character("Thrak", "Ironhide", subresources={})
    assert out["summary"]["level"] == 60
    get = [call for call in c.session.calls if call[0] == "GET"][0]
    assert get[1] == "https://us.api.blizzard.com/profile/wow/character/thrak-ironhide"
    assert get[2] == "profile-forever-us"


def test_missing_subresource_is_remembered():
    c = client({"/thrak-ironhide": Resp(200, {"name": "Thrak"}), "/equipment": Resp(200, {"equipped_items": []})})
    out = c.character("Thrak", "Ironhide")
    assert out["equipment"] == {"equipped_items": []}
    assert out["pvp-summary"] is None
    before = len(c.session.calls)
    c.write(c.key("char", "thrak-ironhide", "summary"), {"name": "Thrak"}, 0)  # force a stale summary
    c.character("Thrak", "Ironhide")
    pvp_calls = [call for call in c.session.calls[before:] if call[0] == "GET" and call[1].endswith("pvp-summary")]
    assert pvp_calls == []  # the 404 is cached for a day


def test_unknown_character_returns_none():
    c = client({})
    assert c.character("Nobody", "Here")["summary"] is None


def test_failure_falls_back_to_last_good():
    c = client({"/thrak-ironhide": Resp(500)})
    c.write(c.key("char", "thrak-ironhide", "summary"), {"name": "Thrak", "level": 42}, 0)
    out = c.character("Thrak", "Ironhide", subresources={})
    assert out["summary"]["level"] == 42
    assert c.last_error


def test_bad_namespace_is_an_error_not_a_crash():
    c = client({"/thrak-ironhide": Resp(403)})
    assert c.character("Thrak", "Ironhide", subresources={})["summary"] is None
    assert "403" in (c.last_error or "")


def test_unconfigured_client_reads_cache_only():
    c = api.BattleNetClient(Cache(), None, "wow-forever", "", "", "us", 5, Session({}))
    assert not c.configured
    assert c.character("Thrak", "Ironhide")["summary"] is None
    c.write(c.key("char", "thrak-ironhide", "summary"), {"name": "Thrak"}, 0)
    assert c.character("Thrak", "Ironhide")["summary"] == {"name": "Thrak"}
    assert c.session.calls == []


class ImageResp(Resp):
    def __init__(self, body: bytes, ctype: str = "image/jpeg"):
        super().__init__(200)
        self.content = body
        self.headers = {"content-type": ctype}


class IconSession(Session):
    def get(self, url, params=None, headers=None, **kw):
        if url.startswith("https://render.worldofwarcraft.com/"):
            self.calls.append(("IMG", url))
            return ImageResp(b"\xff\xd8fakejpeg")
        return super().get(url, params or {}, headers, **kw)


def test_static_namespace_comes_from_the_profile_links():
    c = client({})
    summary = {"character_class": {"key": {"href": "https://us.api.blizzard.com/data/wow/playable-class/8"
                                                   "?namespace=static-1.60.1_70399-forever-us"}}}
    assert c.static_namespace(summary) == "static-1.60.1_70399-forever-us"
    assert c.static_namespace({}) == "static-classic1x-us"


def test_icon_downloads_once_and_caches_for_a_month():
    media = {"assets": [{"key": "icon", "value": "https://render.worldofwarcraft.com/forever-us/icons/56/x.jpg"}]}
    session = IconSession({"/data/wow/media/playable-class/8": Resp(200, media)})
    c = api.BattleNetClient(Cache(), None, "wow-forever", "id", "secret", "us", 5, session)
    data = c.icon("playable-class", 8, "static-1.60.1_70399-forever-us")
    assert data and __import__("base64").b64decode(data).startswith(b"\xff\xd8")
    assert c.icon("playable-class", 8, "static-1.60.1_70399-forever-us") == data
    assert sum(1 for call in session.calls if call[0] == "IMG") == 1


def test_icon_refuses_foreign_hosts_and_remembers_misses():
    media = {"assets": [{"key": "icon", "value": "https://evil.example/x.jpg"}]}
    session = IconSession({"/data/wow/media/item/1": Resp(200, media)})
    c = api.BattleNetClient(Cache(), None, "wow-forever", "id", "secret", "us", 5, session)
    assert c.icon("item", 1, "ns") is None
    assert c.icon("item", 2, "ns") is None  # 404
    before = len(session.calls)
    assert c.icon("item", 2, "ns") is None
    assert len(session.calls) == before  # the miss is remembered


def test_icon_without_credentials_reads_the_cache_only():
    c = api.BattleNetClient(Cache(), None, "wow-forever", "", "", "us", 5, Session({}))
    assert c.icon("playable-class", 8, "ns") is None
    assert c.session.calls == []


class MissingIconSession(IconSession):
    def get(self, url, params=None, headers=None, **kw):
        if url.endswith("/404.jpg"):
            self.calls.append(("IMG", url))
            return Resp(403)  # what the icon server answers for a file it doesn't have
        return super().get(url, params, headers, **kw)


def test_file_icons_need_no_key_and_come_from_the_forever_icon_server():
    session = MissingIconSession({})
    c = api.BattleNetClient(Cache(), None, "wow-forever", "", "", "eu", 5, session)
    data = c.file_icon(api.CLASS_ICON_FILES["mage"])
    assert data and __import__("base64").b64decode(data).startswith(b"\xff\xd8")
    assert session.calls == [("IMG", "https://render.worldofwarcraft.com/forever-eu/icons/56/626001.jpg")]
    assert c.file_icon(626001) == data and len(session.calls) == 1  # cached
    assert c.file_icon(404) is None
    assert c.file_icon(404) is None and len(session.calls) == 2  # the miss is remembered
    assert c.file_icon(None) is None and c.file_icon("x") is None and c.file_icon(0) is None
    assert len(session.calls) == 2


def test_every_classic_class_has_an_icon_file():
    assert set(api.CLASS_ICON_FILES) == {"warrior", "paladin", "hunter", "rogue", "priest", "shaman", "mage",
                                         "warlock", "druid"}
