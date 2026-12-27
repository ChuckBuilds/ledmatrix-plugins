"""
Pluggable Data Source Architecture

This module provides abstract data sources that can be plugged into the sports system
to support different APIs and data providers.
"""

from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple
import requests
import logging
from datetime import datetime, timedelta, timezone
# ESPN date-range helper: core ships it from 3.5.0, the manifest's floor.
from src.common.espn_dates import ESPN_MAX_LIMIT, fetch_espn_scoreboard

class DataSource(ABC):
    """Abstract base class for data sources."""
    
    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self.session = requests.Session()
        
        # Configure retry strategy
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry
        
        retry_strategy = Retry(
            total=5,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
    
    @abstractmethod
    def fetch_live_games(self, sport: str, league: str) -> List[Dict]:
        """Fetch live games for a sport/league."""
    
    @abstractmethod
    def fetch_schedule(self, sport: str, league: str, date_range: tuple) -> List[Dict]:
        """Fetch schedule for a sport/league within date range."""
    
    @abstractmethod
    def fetch_standings(self, sport: str, league: str) -> Dict:
        """Fetch standings for a sport/league."""
    
    def get_headers(self) -> Dict[str, str]:
        """Get headers for API requests."""
        return {
            'User-Agent': 'LEDMatrix/1.0 (+https://github.com/ChuckBuilds/LEDMatrix)',
            'Accept': 'application/json'
        }


class ESPNDataSource(DataSource):
    """ESPN API data source."""
    
    def __init__(self, logger: logging.Logger):
        super().__init__(logger)
        self.base_url = "https://site.api.espn.com/apis/site/v2/sports"
    
    def fetch_live_games(self, sport: str, league: str) -> List[Dict]:
        """Fetch live games from ESPN API."""
        try:
            now = datetime.now()
            formatted_date = now.strftime("%Y%m%d")
            url = f"{self.base_url}/{sport}/{league}/scoreboard"
            data = fetch_espn_scoreboard(
                self.session,
                url,
                params={"dates": formatted_date, "limit": ESPN_MAX_LIMIT},
                headers=self.get_headers(),
                timeout=15,
                logger=self.logger,
            )
            events = data.get('events', [])
            
            # Filter for live games
            live_events = [event for event in events 
                          if event.get('competitions', [{}])[0].get('status', {}).get('type', {}).get('state') == 'in']
            
            self.logger.debug(f"Fetched {len(live_events)} live games for {sport}/{league}")
            return live_events
            
        except Exception as e:
            self.logger.error(f"Error fetching live games from ESPN: {e}")
            return []
    
    def fetch_schedule(self, sport: str, league: str, date_range: tuple) -> List[Dict]:
        """Fetch schedule from ESPN API."""
        try:
            start_date, end_date = date_range
            url = f"{self.base_url}/{sport}/{league}/scoreboard"
            
            params = {
                'dates': f"{start_date.strftime('%Y%m%d')}-{end_date.strftime('%Y%m%d')}",
                "limit": ESPN_MAX_LIMIT
            }
            
            data = fetch_espn_scoreboard(
                self.session,
                url,
                headers=self.get_headers(),
                params=params,
                timeout=15,
                logger=self.logger,
            )
            events = data.get('events', [])
            
            self.logger.debug(f"Fetched {len(events)} scheduled games for {sport}/{league}")
            return events
            
        except Exception as e:
            self.logger.error(f"Error fetching schedule from ESPN: {e}")
            return []
    
    def fetch_standings(self, sport: str, league: str) -> Dict:
        """Fetch standings, or the poll for leagues that have one.

        Order matters and used to be wrong. College leagues publish a poll at
        /rankings and a records table at /standings; professional leagues have
        only /standings. The old code tried /standings first and fell back to
        /rankings only on a 404 -- but college /standings answers 200, so the
        fallback never fired and college rankings came back empty forever.
        Nothing failed; the AP rank badge simply never appeared, and anything
        else keyed off rankings quietly did nothing.

        A 200 that lacks the key is treated as a miss, so a league answering
        both endpoints still ends up with whichever one actually carries a poll.
        """
        league_name = (league or "").lower()
        wants_poll = "college" in league_name or "ncaa" in league_name
        endpoints = ["rankings", "standings"] if wants_poll else ["standings", "rankings"]

        for endpoint in endpoints:
            try:
                url = f"{self.base_url}/{sport}/{league}/{endpoint}"
                response = self.session.get(
                    url, headers=self.get_headers(), timeout=15
                )
                response.raise_for_status()
                data = response.json()
                if endpoint == "rankings" and not data.get("rankings"):
                    continue
                self.logger.debug(f"Fetched {endpoint} for {sport}/{league}")
                return data
            except Exception as e:
                status = getattr(getattr(e, "response", None), "status_code", None)
                # Only a 404 is routine -- it is how a league says "no poll
                # here". Everything else is worth an error, and `status is
                # None` covers the ones that matter most: ConnectionError,
                # Timeout, a body that would not parse. Silencing those left a
                # board that could not reach ESPN with one debug line, and the
                # ranked filter running on an empty table.
                if status != 404:
                    self.logger.error(
                        f"Error fetching {endpoint} from ESPN for "
                        f"{sport}/{league}: {e}"
                    )
        self.logger.debug(
            f"Standings/rankings not available for {sport}/{league} from ESPN API"
        )
        return {}

    def fetch_game_summary(self, sport: str, league: str, event_id: str) -> Optional[Dict]:
        """Fetch the per-game summary (plays, boxscore) from the ESPN API.

        Hockey's goal scorer lives here and nowhere else: the scoreboard feed
        the rest of the plugin runs on carries the score but never who put the
        puck in. Only NHL answers with a `plays` array -- college hockey's
        summary has no play data at all -- which is why the goal-scorer card
        is gated on a league opting in (see espn_summary_sport_league)."""
        try:
            url = f"{self.base_url}/{sport}/{league}/summary"
            response = self.session.get(url, params={"event": event_id}, headers=self.get_headers(), timeout=15)
            response.raise_for_status()

            data = response.json()
            self.logger.debug(f"Fetched game summary for {sport}/{league} event {event_id}")
            return data

        except Exception as e:
            self.logger.error(f"Error fetching game summary from ESPN for {sport}/{league} event {event_id}: {e}")
            return None

    # ESPN's athlete bio/stats live on a different host than the scoreboard
    # (site.web.api vs site.api), under the common/v3 tree.
    _ATHLETE_BASE = "https://site.web.api.espn.com/apis/common/v3/sports"

    def fetch_player_details(self, sport: str, league: str, player_id: str) -> Optional[Dict]:
        """Fetch a player's bio + season stats from ESPN's athlete endpoint.

        Returns a parsed dict (display_name, jersey, position, height, weight,
        age, birthplace, experience, team, headshot_url, stats) or None on any
        failure. The goal card renders from the play alone when this is
        unavailable, so a miss costs detail rather than the card."""
        if not player_id:
            return None
        try:
            url = f"{self._ATHLETE_BASE}/{sport}/{league}/athletes/{player_id}"
            response = self.session.get(url, headers=self.get_headers(), timeout=10)
            if response.status_code != 200:
                self.logger.debug(
                    f"Player bio HTTP {response.status_code} for "
                    f"{sport}/{league} {player_id}"
                )
                return None
            return self._parse_player_details(response.json())
        except Exception as e:
            self.logger.debug(f"Failed to fetch player details for {player_id}: {e}")
            return None

    @staticmethod
    def _parse_player_details(bio_data: Dict) -> Optional[Dict]:
        """Flatten ESPN's athlete record into the fields the card draws.

        Season stats come from `statsSummary`, which is ESPN's own
        position-appropriate pick -- G/A/PTS/+- for a skater, and save
        percentage and GAA for a goaltender -- already ordered for display.
        No separate stats request is needed."""
        try:
            athlete = bio_data.get("athlete") or bio_data
            if not isinstance(athlete, dict):
                return None

            position = athlete.get("position") or {}
            if isinstance(position, dict):
                position = (
                    position.get("abbreviation") or position.get("displayName") or ""
                )

            stat_pairs: List[Tuple[str, str]] = []
            summary = athlete.get("statsSummary") or {}
            for entry in summary.get("statistics") or []:
                if not isinstance(entry, dict):
                    continue
                label = (
                    entry.get("abbreviation")
                    or entry.get("shortDisplayName")
                    or entry.get("name")
                )
                value = entry.get("displayValue")
                if value is None:
                    value = entry.get("value")
                if label and value is not None:
                    stat_pairs.append((str(label), str(value)))

            team = athlete.get("team") or {}
            if not isinstance(team, dict):
                team = {}

            return {
                "player_id": athlete.get("id"),
                "display_name": athlete.get("displayName"),
                "jersey": athlete.get("jersey"),
                "position": position or "",
                "height": athlete.get("displayHeight") or athlete.get("height"),
                "weight": athlete.get("displayWeight") or athlete.get("weight"),
                "age": athlete.get("age"),
                "birthplace": athlete.get("displayBirthPlace"),
                "experience": athlete.get("displayExperience"),
                "headshot_url": (athlete.get("headshot") or {}).get("href"),
                "team_abbr": team.get("abbreviation"),
                "stat_pairs": stat_pairs,
                "stats_title": summary.get("displayName") if stat_pairs else None,
            }
        except Exception:
            return None


#: HockeyTech (LeagueStat) feeds for leagues ESPN does not carry. The keys are
#: the public ones each league's own website sends from the browser; a
#: league's config may override ``hockeytech_key`` if one is ever rotated.
HOCKEYTECH_LEAGUES: Dict[str, Dict[str, str]] = {
    "ohl": {"client_code": "ohl", "key": "f1aa699db3d81487"},
    "pwhl": {"client_code": "pwhl", "key": "446521baf8c38984"},
}

#: HockeyTech GameStatus codes. 1 and 4 are what every scheduled and final
#: game in the feed carries; 2 (in progress) and 3 (unofficial final, the
#: minutes between the horn and the league signing the sheet) are the codes
#: LeagueStat uses for the states in between.
_HT_SCHEDULED, _HT_IN_PROGRESS, _HT_UNOFFICIAL_FINAL, _HT_FINAL = "1", "2", "3", "4"

#: Words in a status string that mean the game will not be played as listed.
_HT_NOT_PLAYED = (
    ("postpon", "STATUS_POSTPONED"),
    ("cancel", "STATUS_CANCELED"),
    ("suspend", "STATUS_SUSPENDED"),
    ("delay", "STATUS_DELAYED"),
)

#: A club's code can differ between seasons of the same year: PWHL Las Vegas
#: is VEG in the 2026-27 preseason and VGS in the regular season. Games and
#: favourites are both read through this, so either spelling matches.
#: ponytail: hand-kept table; key teams by HockeyTech id if more codes drift.
HOCKEYTECH_CODE_ALIASES: Dict[str, str] = {"VEG": "VGS"}


def _ht_clock(value) -> str:
    """HockeyTech's "MM:SS" as ESPN's "M:SS". Core's game-over check only
    reads "0:00" as a clock at zero, so "00:00" would never end a game."""
    minutes, _, seconds = _ht_text(value).partition(":")
    return f"{_ht_int(minutes)}:{seconds}" if seconds else "0:00"


def _ht_logo(value) -> Optional[str]:
    """The full-size logo for a feed logo URL. The scorebar names a 50x50
    thumbnail, and logos are only ever scaled down to fit a panel."""
    url = _ht_text(value)
    return url.replace("/logos/50x50/", "/logos/") if url else None


def _ht_int(value, default: int = 0) -> int:
    """HockeyTech sends numbers as strings for some leagues, ints for others."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _ht_text(value) -> str:
    return "" if value is None else str(value).strip()


class HockeyTechDataSource(DataSource):
    """HockeyTech / LeagueStat scorebar feed, reshaped into ESPN events.

    OHL and PWHL are not on ESPN (its scoreboard answers 400 for both), but
    their own sites run on HockeyTech's ``modulekit`` scorebar, which lists
    every game in a window of days with score, clock, period and records.
    Everything downstream of the fetch -- extraction, selection, rendering --
    reads ESPN's event shape, so this adapts the feed to it once, here, and
    nothing else in the plugin has to know the league came from elsewhere.
    """

    BASE_URL = "https://lscluster.hockeytech.com/feed/index.php"
    #: The scorebar's window is counted in days either side of today.
    _MAX_DAYS = 60

    def __init__(self, logger: logging.Logger, league: str,
                 key_override: Optional[str] = None):
        super().__init__(logger)
        info = HOCKEYTECH_LEAGUES.get(league)
        if info is None:
            raise ValueError(f"No HockeyTech feed known for league {league!r}")
        self.league = league
        self.client_code = info["client_code"]
        self.key = (key_override or "").strip() or info["key"]

    def fetch_scorebar(self, days_back: int, days_ahead: int,
                       timeout: int = 15) -> List[Dict]:
        """The raw scorebar games for ``days_back``..``days_ahead``. Raises on
        a transport or parse failure so callers can tell "no games" apart from
        "could not ask"."""
        params = {
            "feed": "modulekit",
            "view": "scorebar",
            "fmt": "json",
            "lang": "en",
            "client_code": self.client_code,
            "key": self.key,
            "numberofdaysback": max(0, min(self._MAX_DAYS, int(days_back))),
            "numberofdaysahead": max(0, min(self._MAX_DAYS, int(days_ahead))),
        }
        response = self.session.get(
            self.BASE_URL, params=params, headers=self.get_headers(), timeout=timeout
        )
        response.raise_for_status()
        data = response.json()
        games = ((data or {}).get("SiteKit") or {}).get("Scorebar") or []
        return [g for g in games if isinstance(g, dict)]

    @staticmethod
    def _status(game: Dict) -> Dict:
        """An ESPN ``status`` block for one scorebar game."""
        code = _ht_text(game.get("GameStatus"))
        long_text = _ht_text(game.get("GameStatusStringLong")) or _ht_text(
            game.get("GameStatusString"))
        lowered = long_text.lower()
        period_short = _ht_text(game.get("PeriodNameShort")).upper()
        period = _ht_int(game.get("Period"))
        # ESPN's numbering, which the scorebug reads: 4 is the first overtime
        # and 5 the shootout (or a second overtime, which HockeyTech already
        # numbers 5).
        if period_short == "SO":
            period = max(period, 5)
        elif period_short.startswith("OT"):
            period = max(period, 4)

        not_played = next(
            (name for word, name in _HT_NOT_PLAYED if word in lowered), None)
        if not_played:
            state, name, completed = "post", not_played, False
        elif code in (_HT_FINAL, _HT_UNOFFICIAL_FINAL) or lowered.startswith("final"):
            state, name, completed = "post", "STATUS_FINAL", True
        elif code == _HT_IN_PROGRESS:
            state, completed = "in", False
            name = ("STATUS_END_PERIOD" if _ht_int(game.get("Intermission"))
                    else "STATUS_IN_PROGRESS")
        else:
            state, name, completed = "pre", "STATUS_SCHEDULED", False

        clock = _ht_clock(game.get("GameClock"))
        if state == "in":
            label = "INT" if name == "STATUS_END_PERIOD" else (period_short or str(period))
            short_detail = f"{clock} - {label}"
        else:
            short_detail = long_text
        return {
            "clock": 0,
            "displayClock": clock,
            "period": period,
            "type": {
                "name": name,
                "state": state,
                "completed": completed,
                "description": long_text,
                "detail": long_text,
                "shortDetail": short_detail,
            },
        }

    @staticmethod
    def _competitor(game: Dict, side: str, home_away: str) -> Dict:
        """``side`` is HockeyTech's field prefix: "Home" or "Visitor"."""
        wins = _ht_int(game.get(f"{side}Wins"))
        losses = _ht_int(game.get(f"{side}RegulationLosses"))
        ot_losses = (_ht_int(game.get(f"{side}OTLosses"))
                     + _ht_int(game.get(f"{side}ShootoutLosses")))
        code = _ht_text(game.get(f"{side}Code"))
        code = HOCKEYTECH_CODE_ALIASES.get(code, code)
        nickname = _ht_text(game.get(f"{side}Nickname"))
        return {
            "id": _ht_text(game.get(f"{side}ID")),
            "homeAway": home_away,
            "score": str(_ht_int(game.get(f"{side}Goals"))),
            "team": {
                "id": _ht_text(game.get(f"{side}ID")),
                "abbreviation": code or nickname[:3].upper(),
                "displayName": _ht_text(game.get(f"{side}LongName")),
                "shortDisplayName": nickname,
                "name": nickname,
                "location": _ht_text(game.get(f"{side}City")),
                "logo": _ht_logo(game.get(f"{side}Logo")),
            },
            "records": [{
                "name": "overall",
                "type": "total",
                "summary": f"{wins}-{losses}-{ot_losses}",
            }],
            "statistics": [],
        }

    @classmethod
    def to_espn_event(cls, game: Dict) -> Optional[Dict]:
        """One scorebar game as an ESPN scoreboard event, or None if it lacks
        what every event needs (an id, a start time and both teams)."""
        game_id = _ht_text(game.get("ID"))
        date = _ht_text(game.get("GameDateISO8601"))
        if not game_id or not date:
            return None
        home = cls._competitor(game, "Home", "home")
        away = cls._competitor(game, "Visitor", "away")
        if not home["team"]["abbreviation"] or not away["team"]["abbreviation"]:
            return None
        status = cls._status(game)
        return {
            "id": game_id,
            "date": date,
            "name": f"{away['team']['displayName']} at {home['team']['displayName']}",
            "shortName": f"{away['team']['abbreviation']} @ {home['team']['abbreviation']}",
            "status": status,
            "competitions": [{
                "id": game_id,
                "date": date,
                "status": status,
                "competitors": [home, away],
                "venue": {"fullName": _ht_text(game.get("venue_name"))},
            }],
        }

    def events_for(self, days_back: int, days_ahead: int) -> List[Dict]:
        """ESPN-shaped events for the window, oldest first. Raises like
        fetch_scorebar."""
        events = []
        for game in self.fetch_scorebar(days_back, days_ahead):
            event = self.to_espn_event(game)
            if event is not None:
                events.append(event)
        return events

    def todays_events(self) -> List[Dict]:
        """What the live managers poll: today, and last night for a game
        running past midnight."""
        return self.events_for(1, 1)

    def fetch_live_games(self, sport: str, league: str) -> List[Dict]:
        try:
            return [e for e in self.events_for(1, 1)
                    if e["status"]["type"]["state"] == "in"]
        except Exception as e:
            self.logger.error(f"Error fetching live games from HockeyTech ({self.league}): {e}")
            return []

    def fetch_schedule(self, sport: str, league: str, date_range: tuple) -> List[Dict]:
        """Events whose start falls in ``date_range`` (two aware datetimes).

        The scorebar is asked for whole days either side of today, and out of
        season it answers with the league's most recent and next games
        whatever the window -- so the result is filtered to the range, or a
        May playoff final would sit on the Recent screen all summer.
        """
        try:
            start, end = date_range
            now = datetime.now(start.tzinfo)
            back = max(0, (now - start).days + 1)
            ahead = max(0, (end - now).days + 1)
            events = self.events_for(back, ahead)
        except Exception as e:
            self.logger.error(f"Error fetching schedule from HockeyTech ({self.league}): {e}")
            return []
        kept = []
        for event in events:
            try:
                when = datetime.fromisoformat(event["date"].replace("Z", "+00:00"))
            except ValueError:
                continue
            if when.tzinfo is None or start <= when <= end:
                kept.append(event)
        return kept

    def fetch_standings(self, sport: str, league: str) -> Dict:
        """No poll and no standings feed is used: records ride on the scorebar."""
        return {}


#: IIHF tournament ids of the World Juniors (WM20, Top Division), by the year
#: the tournament ends in. The API has no public index to look them up in.
#: ponytail: hand-kept table; add a line when the next id appears.
WJC_TOURNAMENTS: Dict[int, int] = {2027: 781, 2028: 786}

#: Countries that play, or are likely to be promoted into, the top division.
#: Any other code is shown as the code itself.
WJC_TEAM_NAMES: Dict[str, str] = {
    "AUT": "Austria", "CAN": "Canada", "CZE": "Czechia", "DEN": "Denmark",
    "FIN": "Finland", "GER": "Germany", "KAZ": "Kazakhstan", "LAT": "Latvia",
    "NOR": "Norway", "SLO": "Slovenia", "SUI": "Switzerland", "SVK": "Slovakia",
    "SWE": "Sweden", "USA": "United States",
}

#: The feed's period names, in ESPN's numbering (4 is overtime, 5 the
#: shootout -- "GWS", game-winning shots), with the game minute each ends at.
_IIHF_PERIODS = {"1": (1, 20), "2": (2, 40), "3": (3, 60), "OT": (4, None), "GWS": (5, None)}


def _iihf_team_decided(code: str) -> bool:
    """False for an unfilled playoff slot: "A5", "QF", "SF", "WSF", "LSF"."""
    return len(code) == 3 and code.isalpha() and code not in ("WSF", "LSF")


class IIHFDataSource(DataSource):
    """The IIHF's Game Center API, reshaped into ESPN events (World Juniors).

    ESPN has no World Juniors league (its scoreboard answers 400), but the
    JSON behind iihf.com's own game pages lists the whole tournament in one
    small request. It is undocumented, so everything read from it is optional
    except a game's number, start and teams.
    """

    BASE_URL = "https://game-center-api.iihf.com/game-center/tournaments"
    _LOGO_URL = "https://a.espncdn.com/i/teamlogos/countries/500/{code}.png"

    def __init__(self, logger: logging.Logger):
        super().__init__(logger)
        self._unknown_season_logged: Optional[int] = None
        #: The last play-by-play read for each game, kept for a failed request.
        self._last_plays: Dict[tuple, List[Dict]] = {}

    def _get(self, path: str, timeout: int = 15) -> Dict:
        response = self.session.get(
            f"{self.BASE_URL}/{path}", headers=self.get_headers(), timeout=timeout)
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else {}

    def tournament_id(self, now: Optional[datetime] = None) -> Optional[int]:
        """This season's tournament, or None (logged once) when its id is not
        known. A season runs July to June and is named for the year it ends."""
        now = now or datetime.now()
        season = now.year + (1 if now.month >= 7 else 0)
        found = WJC_TOURNAMENTS.get(season)
        if found is None and self._unknown_season_logged != season:
            self._unknown_season_logged = season
            self.logger.warning(
                f"No IIHF tournament id known for the {season} World Juniors; "
                "update the plugin to follow it")
        return found

    def fetch_games(self, tournament: int) -> List[Dict]:
        """Every game of the tournament. Raises on a transport or parse failure,
        and on an answer with no game list, so that it never passes for an
        empty schedule and replaces the last good one."""
        games = self._get(f"{tournament}/schedule").get("games")
        if not isinstance(games, list):
            raise ValueError("IIHF schedule answer has no game list")
        return [g for g in games if isinstance(g, dict)]

    def fetch_game_events(self, tournament: int, number: int) -> List[Dict]:
        """One game's play-by-play. Raises like fetch_games."""
        events = self._get(f"{tournament}/games/{number}/events").get("events") or []
        return [e for e in events if isinstance(e, dict)]

    @staticmethod
    def period_and_clock(plays: List[Dict]) -> tuple:
        """(period, "M:SS" left at the latest play) from a play-by-play.

        The feed has no running clock, only game time elapsed at each play, so
        this is the time at the last whistle, shot or goal. The clock is ""
        where it would mislead: overtime, whose length depends on the round,
        and 0:00 from the third period on, which core reads as the game being
        over -- the feed's own status says when it is.
        """
        name = max((p for p in (_ht_text(e.get("period")) for e in plays)
                    if p in _IIHF_PERIODS),
                   key=lambda p: _IIHF_PERIODS[p][0], default=None)
        if name is None:
            return 0, ""
        period, ends = _IIHF_PERIODS[name]
        if ends is None:
            return period, ""
        elapsed = (ends - 20) * 60
        for play in plays:
            if _ht_text(play.get("period")) != name:
                continue
            minutes, _, seconds = _ht_text(play.get("time")).partition(":")
            at = _ht_int(minutes) * 60 + _ht_int(seconds)
            if at <= ends * 60:
                elapsed = max(elapsed, at)
        left = ends * 60 - elapsed
        if left == 0 and period >= 3:
            return period, ""
        return period, f"{left // 60}:{left % 60:02d}"

    @staticmethod
    def _records(games: List[Dict]) -> Dict[str, str]:
        """Each team's W-L-OTL in this tournament, shootout losses in OTL."""
        tally: Dict[str, List[int]] = {}
        for game in games:
            if _ht_text(game.get("status")) != "completed":
                continue
            home, away = _ht_text(game.get("homeTeamCode")), _ht_text(game.get("guestTeamCode"))
            margin = _ht_int(game.get("homeScore")) - _ht_int(game.get("guestScore"))
            if not margin:
                continue
            winner, loser = (home, away) if margin > 0 else (away, home)
            extra = bool(game.get("overtime") or game.get("shootout"))
            tally.setdefault(winner, [0, 0, 0])[0] += 1
            tally.setdefault(loser, [0, 0, 0])[2 if extra else 1] += 1
        return {code: "-".join(map(str, wlo)) for code, wlo in tally.items()}

    @staticmethod
    def _status(game: Dict, plays: Optional[List[Dict]]) -> Dict:
        status = _ht_text(game.get("status"))
        text = _ht_text(game.get("statusText"))
        clock, period = "0:00", 0
        not_played = next(
            (name for word, name in _HT_NOT_PLAYED if word in f"{status} {text}".lower()), None)
        if not_played:
            state, name, completed, detail = "post", not_played, False, text or status.title()
        elif status == "completed":
            state, name, completed = "post", "STATUS_FINAL", True
            period = 5 if game.get("shootout") else 4 if game.get("overtime") else 3
            detail = {3: "Final", 4: "Final/OT", 5: "Final/SO"}[period]
        elif status == "inPlay":
            state, name, completed = "in", "STATUS_IN_PROGRESS", False
            if text.lower().endswith("ended") and not text.lower().startswith("pre"):
                # "Period 1 Ended", for the whole intermission. The last play
                # was some seconds before the horn, so its clock would sit
                # there looking stuck. No clock: 0:00 in the third reads as over.
                name, clock = "STATUS_END_PERIOD", ""
                period = next((int(c) for c in text if c in "123"), 0)
                if not period and plays:
                    period = IIHFDataSource.period_and_clock(plays)[0]
                detail = (f"INT {period}" if period in (1, 2) else "End P3" if period == 3
                          else "End OT" if period == 4 else "INT")
            elif plays is None:
                # Not looked up, or the lookup failed. A period break is drawn
                # as its status text, so this reads "Live", not a wrong period.
                name, clock, detail = "STATUS_END_PERIOD", "", "Live"
            else:
                period, clock = IIHFDataSource.period_and_clock(plays)
                detail = text or "In Progress"
        else:
            state, name, completed, detail = "pre", "STATUS_SCHEDULED", False, text or "Scheduled"
        return {
            "clock": 0,
            "displayClock": clock,
            "period": period,
            "type": {
                "name": name, "state": state, "completed": completed,
                "description": detail, "detail": detail, "shortDetail": detail,
            },
        }

    @classmethod
    def to_espn_event(cls, tournament: int, game: Dict, records: Dict[str, str],
                      plays: Optional[List[Dict]] = None) -> Optional[Dict]:
        """One game as an ESPN scoreboard event, or None if it has no number,
        no start time, or a playoff slot whose team is not decided yet."""
        number, date = _ht_text(game.get("number")), _ht_text(game.get("dateTime"))
        home, away = _ht_text(game.get("homeTeamCode")), _ht_text(game.get("guestTeamCode"))
        if not (number and date and _iihf_team_decided(home) and _iihf_team_decided(away)):
            return None

        def competitor(code, side, score):
            name = WJC_TEAM_NAMES.get(code, code)
            return {
                "id": code,
                "homeAway": side,
                "score": str(_ht_int(score)),
                "team": {
                    "id": code, "abbreviation": code, "displayName": name,
                    "shortDisplayName": name, "name": name, "location": name,
                    "logo": cls._LOGO_URL.format(code=code.lower()),
                },
                "records": [{"name": "overall", "type": "total",
                             "summary": records.get(code, "0-0-0")}],
                "statistics": [],
            }

        event_id = f"iihf-{tournament}-{number}"
        status = cls._status(game, plays)
        return {
            "id": event_id,
            "date": date,
            "name": f"{WJC_TEAM_NAMES.get(away, away)} at {WJC_TEAM_NAMES.get(home, home)}",
            "shortName": f"{away} @ {home}",
            "status": status,
            "competitions": [{
                "id": event_id,
                "date": date,
                "status": status,
                "competitors": [competitor(home, "home", game.get("homeScore")),
                                competitor(away, "away", game.get("guestScore"))],
                "venue": {"fullName": _ht_text(game.get("venue"))},
            }],
        }

    def events_for(self, days_back: int, days_ahead: int,
                   with_clock: bool = False) -> List[Dict]:
        """ESPN-shaped events from ``days_back`` days ago to ``days_ahead``
        ahead. ``with_clock`` also asks for the play-by-play of each game in
        progress, one request each. Raises like fetch_games."""
        tournament = self.tournament_id()
        if tournament is None:
            return []
        games = self.fetch_games(tournament)
        records = self._records(games)
        now = datetime.now(timezone.utc)
        start, end = now - timedelta(days=days_back), now + timedelta(days=days_ahead)
        events = []
        for game in games:
            try:
                when = datetime.fromisoformat(
                    _ht_text(game.get("dateTime")).replace("Z", "+00:00"))
            except ValueError:
                continue
            if when.tzinfo is None or not start <= when <= end:
                continue
            plays = None
            if with_clock and _ht_text(game.get("status")) == "inPlay":
                key = (tournament, game.get("number"))
                try:
                    self._last_plays[key] = self.fetch_game_events(*key)
                except Exception as e:  # the score is worth showing without it
                    self.logger.debug(f"IIHF play-by-play fetch failed: {e}")
                plays = self._last_plays.get(key)
            event = self.to_espn_event(tournament, game, records, plays)
            if event is not None:
                events.append(event)
        return events

    def todays_events(self) -> List[Dict]:
        return self.events_for(1, 1, with_clock=True)

    def fetch_live_games(self, sport: str, league: str) -> List[Dict]:
        try:
            return [e for e in self.todays_events()
                    if e["status"]["type"]["state"] == "in"]
        except Exception as e:
            self.logger.error(f"Error fetching live games from the IIHF: {e}")
            return []

    def fetch_schedule(self, sport: str, league: str, date_range: tuple) -> List[Dict]:
        try:
            start, end = date_range
            now = datetime.now(timezone.utc)
            return self.events_for(max(0, (now - start).days + 1),
                                   max(0, (end - now).days + 1))
        except Exception as e:
            self.logger.error(f"Error fetching schedule from the IIHF: {e}")
            return []

    def fetch_standings(self, sport: str, league: str) -> Dict:
        """Records are counted from the schedule; no standings request is made."""
        return {}


# Factory function removed - sport classes now instantiate data sources directly
