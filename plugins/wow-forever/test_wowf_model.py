"""WoW: Forever data logic: Battle.net and companion normalisation, merging,
rested projection, celebrations and the small formatters."""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wowf_model as model  # noqa: E402

with open(os.path.join(HERE, "test", "fixtures", "raw_payloads.json"), encoding="utf-8") as fh:
    RAW = json.load(fh)
NOW = RAW["sync_payload"]["generated_at"] + 25 * 60


def test_normalize_api_reads_the_profile_summary():
    out = model.normalize_api(RAW["summary"])
    assert (out["name"], out["surname"]) == ("Thrak", "Ironhide")
    assert out["level"] == 60
    assert (out["class"], out["race"], out["faction"]) == ("warrior", "orc", "horde")
    assert out["ruleset"] == "pvp"
    assert out["guild"] == "Ashen Vanguard"
    assert out["ilvl"] == 58
    assert out["last_login"] < 1e11  # milliseconds converted to seconds


def test_normalize_api_reads_gear_reps_professions_and_pvp():
    out = model.normalize_api(RAW["summary"], RAW["equipment"], RAW["reputations"], RAW["professions"],
                              RAW["pvp_summary"])
    assert out["durability"] == 15  # 12/80 is the worst piece
    assert out["gear_quality"]["epic"] == 2
    reps = {r["name"]: r for r in out["reps"]}
    assert reps["Orgrimmar"]["standing"] == model.EXALTED
    assert reps["Frostwolf Clan"]["standing"] == 6
    profs = {p["name"]: p for p in out["professions"]}
    assert profs["Mining"]["skill"] == 300
    assert profs["Blacksmithing"]["skill"] == 287  # read from the tiers shape
    assert profs["First Aid"]["secondary"] is True
    assert (out["honor"], out["rank"], out["honorable_kills"]) == (18450, 11, 2412)


def test_normalize_api_reads_real_forever_shapes():
    live = RAW["forever_live"]
    out = model.normalize_api(live["summary"], live["equipment"], live["reputations"], live["professions"],
                              live["pvp_summary"])
    assert (out["name"], out["surname"]) == ("Zuli", "Moonfang")
    assert (out["class"], out["race"], out["faction"]) == ("mage", "troll", "horde")
    assert out["level"] == 36
    assert out["ruleset"] == "pvp"  # {"name": "PvP", "id": 1}
    assert out["guild"] == "Moonlit Path"
    assert "ilvl" not in out  # Forever's equipment carries no item levels
    assert out["durability"] == 45  # parsed from "Durability 18 / 40"
    assert out["gear_quality"]["rare"] == 3
    assert out["honorable_kills"] == 47
    assert not out.get("rank")  # pvp_rank 0 = unranked
    reps = {r["name"]: r for r in out["reps"]}
    assert reps["Bloodsail Buccaneers"]["standing"] == 0  # Hated
    assert reps["Ratchet"]["standing"] == 4  # Friendly
    profs = {p["name"]: p for p in out["professions"]}
    assert (profs["Alchemy"]["skill"], profs["Alchemy"]["max"]) == (142, 150)
    assert profs["Cooking"]["secondary"] is True
    # API-only extras: XP into the level, battleground record, the most worn items
    assert (out["xp"], out["xp_max"]) == (44892, model.XP_TO_LEVEL[36])
    assert 0.6 < model.xp_fraction(out) < 0.65
    assert (out["bg_played"], out["bg_won"]) == (1, 0)
    assert model.bg_record(out) == (0, 1)
    assert out["bg_maps"][0]["name"] == "Darkspear Islands"
    assert out["worn"][0]["slot"] == "Shoulders" and (out["worn"][0]["cur"], out["worn"][0]["max"]) == (18, 40)
    assert len(out["worn"]) <= 4


def test_api_xp_gives_way_to_the_companion_and_to_a_new_level():
    live = RAW["forever_live"]
    api = model.normalize_api(live["summary"])
    assert api["xp_level"] == 36
    # the companion knows the real figures
    merged = model.merge(api, {"xp": 100, "xp_max": 70000, "level": 36}, None, 1.0, 2.0)
    assert (merged["xp"], merged["xp_max"]) == (100, 70000)
    # the companion saw a ding but no XP: the API's figures are for the old level
    merged = model.merge(api, {"level": 37}, None, 1.0, 2.0)
    assert "xp" not in merged and "xp_max" not in merged


def test_last_seen_takes_the_newest_stamp():
    assert model.last_seen({}) is None
    assert model.last_seen({"last_login": 100.0, "logout_at": 300, "updated_at": 200}) == 300


def test_normalize_api_tolerates_garbage():
    assert model.normalize_api(None) == {}
    out = model.normalize_api({"name": "Solo Name", "level": "x", "character_class": "nope"},
                              {"equipped_items": ["bad", {"durability": "?"}]}, {"reputations": [None]},
                              {"primaries": [None]}, {"pvp_rank": {"rank": None}})
    assert (out["name"], out["surname"]) == ("Solo", "Name")
    assert "level" not in out


def test_companion_and_api_merge_newest_wins():
    comp = model.normalize_companion(RAW["sync_payload"]["characters"][0])
    api = model.normalize_api(dict(RAW["summary"], level=59))
    newer = model.merge(api, comp, None, api_at=100.0, companion_at=200.0)
    assert newer["level"] == 60 and newer["money"] == 4825317
    older = model.merge(api, comp, None, api_at=300.0, companion_at=200.0)
    assert older["level"] == 59  # the API is newer for live fields
    assert older["money"] == 4825317  # but only the companion has gold
    assert older["key"] == "thrak-ironhide"


def test_manual_nickname_and_key():
    char = model.merge({}, {"name": "Zuli", "surname": "Moonfang"}, {"name": "Zuli", "surname": "Moonfang",
                                                                    "nickname": "Zz"})
    assert model.display_name(char) == "Zz" and model.full_name(char) == "Zz"
    assert model.char_key("Thrak", "Ironhide") == "thrak-ironhide"
    assert model.split_full_name("Thrak Ironhide") == ("Thrak", "Ironhide")
    assert model.split_full_name("Thrak-Ironhide") == ("Thrak", "Ironhide")


def test_rested_grows_while_offline_and_caps():
    char = {"level": 30, "xp": 0, "xp_max": 10000, "rested": 0, "resting": True, "logout_at": 0}
    eight_hours = model.rested_now(char, 8 * 3600)
    assert abs(eight_hours["frac"] - 0.05) < 1e-6
    outside = model.rested_now(dict(char, resting=False), 8 * 3600)
    assert abs(outside["frac"] - 0.0125) < 1e-6
    capped = model.rested_now(char, 60 * 86400)
    assert capped["full"] and abs(capped["frac"] - 1.5) < 1e-6
    bonus = model.rested_now(char, 60 * 86400, well_rested_rank=5)
    assert abs(bonus["frac"] - 1.8) < 1e-6
    assert model.rested_now(dict(char, level=60), 100) is None
    assert model.rested_now({"level": 10}, 100) is None


def test_rested_full_in_counts_down():
    char = {"level": 30, "xp": 0, "xp_max": 10000, "rested": 0, "resting": True, "logout_at": 0}
    r = model.rested_now(char, 0)
    assert abs(r["full_in"] - 30 * 8 * 3600) < 1  # 150% at 5% per 8h


def test_events_fire_on_change_only():
    a = {"level": 36, "rank": 2, "reps": [{"name": "Orgrimmar", "standing": 6}], "mail": {"count": 0},
         "key": "k", "xp_max": 100, "rested": 0}
    b = dict(a, level=37, rank=3, reps=[{"name": "Orgrimmar", "standing": 7}], mail={"count": 2, "unread": True})
    on = {k: True for k in ("level_up", "rank_up", "exalted", "mail", "rested_full")}
    first = model.snapshot([a], 0)
    assert model.detect_events(None, first, 0, on) == []
    events = model.detect_events(first, model.snapshot([b], 10), 10, on)
    assert {e["kind"] for e in events} == {"ding", "rank", "exalted", "mail"}
    off = dict(on, level_up=False)
    assert "ding" not in {e["kind"] for e in model.detect_events(first, model.snapshot([b], 10), 10, off)}


def test_alert_queue_orders_and_spaces():
    q = model.AlertQueue(min_gap=20)
    q.add([{"kind": "mail", "key": "m", "detected_at": 1}, {"kind": "ding", "key": "d", "detected_at": 2}])
    assert q.take(100)["kind"] == "ding"
    q.finish()
    assert q.take(105) is None  # spaced apart
    assert q.take(121)["kind"] == "mail"
    q.finish()
    assert q.add([{"kind": "ding", "key": "d", "detected_at": 3}]) == 0  # shown once


def test_formatters():
    assert model.fmt_gold(80629) == "8G 6S"
    assert model.fmt_gold(629) == "6S 29C"
    assert model.fmt_gold(4825317, short=True) == "482G"
    assert model.fmt_duration(187000) == "2D 3H"
    assert model.fmt_duration(3000) == "50M"
    assert model.fmt_duration(10) == "NOW"
    assert model.fmt_thousands(18450) == "18.4K" or model.fmt_thousands(18450) == "18.5K"
    assert model.rank_name(14, "alliance") == "Grand Marshal"
    assert model.rank_name(14, "horde", short=True) == "HWL"
    assert model.rank_name(0) == "Unranked"


def test_season_progress():
    import calendar
    start = calendar.timegm((2026, 11, 4, 0, 0, 0))
    s = model.season_progress("2026-11-04", start + 24 * 86400)
    assert s["week"] == 4 and s["weeks"] == 10
    assert model.season_progress("2026-11-04", start - 1)["week"] == 0
    assert model.season_progress("2026-11-04", start + 80 * 86400)["over"]
    assert model.season_progress("nope", start) is None


def test_rep_list_watchlist_then_best():
    char = {"reps": [{"name": "Orgrimmar", "standing": 7, "value": 0, "max": 0},
                     {"name": "Frostwolf Clan", "standing": 6, "value": 1, "max": 2},
                     {"name": "Undercity", "standing": 4, "value": 1, "max": 2}], "watched_rep": "Undercity"}
    assert [r["name"] for r in model.rep_list(char, ["frostwolf"])] == ["Frostwolf Clan"]
    assert [r["name"] for r in model.rep_list(char)][0] == "Undercity"
    assert [r["name"] for r in model.rep_list(char, use_watched=False)][0] == "Orgrimmar"
