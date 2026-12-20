import copy
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

import pytz
import requests

from basketball import Basketball, BasketballLive
from sports import SportsRecent, SportsUpcoming
from src.common.espn_dates import ESPN_MAX_LIMIT, fetch_espn_scoreboard, get_espn_scoreboard

# Constants
# ESPN's group id for all of Division I. Without it the college scoreboard
# lists only the day's featured games (5 of 37 men's games on 2026-12-20).
_DIVISION_I_GROUP = "50"

ESPN_NCAAWB_SCOREBOARD_URL = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard"
)


class BaseNCAAWBasketballManager(Basketball):
    """Base class for NCAA Women's Basketball managers with common functionality."""

    # Class variables for warning tracking
    _no_data_warning_logged = False
    _last_warning_time = 0
    _warning_cooldown = 60
    _shared_data = None
    _last_shared_update = 0

    def __init__(self, config: Dict[str, Any], display_manager, cache_manager):
        self.logger = logging.getLogger("NCAAW")
        super().__init__(
            config=config,
            display_manager=display_manager,
            cache_manager=cache_manager,
            logger=self.logger,
            sport_key="ncaaw",
        )

        # Check display modes to determine what data to fetch
        display_modes = self.mode_config.get("display_modes", {})
        self.recent_enabled = display_modes.get("ncaaw_recent", False)
        self.upcoming_enabled = display_modes.get("ncaaw_upcoming", False)
        self.live_enabled = display_modes.get("ncaaw_live", False)

        self.logger.info(
            f"Initialized NCAA Women's manager with display dimensions: {self.display_width}x{self.display_height}"
        )
        self.logger.info(f"Logo directory: {self.logo_dir}")
        self.logger.info(
            f"Display modes - Recent: {self.recent_enabled}, Upcoming: {self.upcoming_enabled}, Live: {self.live_enabled}"
        )
        self.league = "womens-college-basketball"
        
        # Cache for team ID lookups
        self._team_id_cache = {}
        self._team_id_cache_timestamp = 0
        self._team_id_cache_duration = 86400  # Cache team IDs for 24 hours

    def _get_team_id(self, team_abbr: str) -> Optional[str]:
        """Get team ID from abbreviation using ESPN teams endpoint."""
        # Check cache first
        current_time = time.time()
        if (
            team_abbr in self._team_id_cache
            and current_time - self._team_id_cache_timestamp < self._team_id_cache_duration
        ):
            return self._team_id_cache[team_abbr]
        
        try:
            url = f"https://site.api.espn.com/apis/site/v2/sports/{self.sport}/{self.league}/teams"
            response = self.session.get(url, params={"limit": 500}, headers=self.headers, timeout=15)
            response.raise_for_status()
            data = response.json()
            
            teams = data.get("sports", [{}])[0].get("leagues", [{}])[0].get("teams", [])
            for team_obj in teams:
                team = team_obj.get("team", {})
                if team.get("abbreviation", "").upper() == team_abbr.upper():
                    team_id = team.get("id")
                    if team_id:
                        self._team_id_cache[team_abbr] = str(team_id)
                        self._team_id_cache_timestamp = current_time
                        return str(team_id)
            
            self.logger.warning(f"Team ID not found for abbreviation: {team_abbr}")
            return None
        except Exception as e:
            self.logger.error(f"Error fetching team ID for {team_abbr}: {e}")
            return None

    def _fetch_team_schedule(self, team_id: str, season_year: int, use_cache: bool = True) -> Optional[Dict]:
        """Fetch a team's full season schedule.

        Raw events are cached without record enrichment so that records
        stay fresh (they are injected on every read via the base-class
        ``_enrich_events_with_records`` helper).
        """
        cache_key = f"{self.sport_key}_team_{team_id}_schedule_{season_year}"
        record_summary_key = f"{self.sport_key}_team_{team_id}_record_summary"

        # Check cache first
        if use_cache:
            cached_data = self.cache_manager.get(cache_key)
            if cached_data:
                if isinstance(cached_data, dict) and "events" in cached_data:
                    self.logger.debug(f"Using cached team schedule for team {team_id}")
                    events = cached_data["events"]
                elif isinstance(cached_data, list):
                    self.logger.debug(f"Using cached team schedule (legacy format) for team {team_id}")
                    events = cached_data
                else:
                    events = None

                if events is not None:
                    # Deep-copy so enrichment doesn't mutate the cached object
                    events = copy.deepcopy(events)
                    summary = self.cache_manager.get(record_summary_key, max_age=3600)
                    if isinstance(summary, str):
                        self._enrich_events_with_records(events, team_id, summary)
                    return {"events": events}

        try:
            url = f"https://site.api.espn.com/apis/site/v2/sports/{self.sport}/{self.league}/teams/{team_id}/schedule"
            response = self.session.get(url, params={"season": str(season_year)}, headers=self.headers, timeout=30)
            response.raise_for_status()
            data = response.json()

            # Extract events from response
            events = data.get("events", [])

            # Cache raw events (without enriched records)
            self.cache_manager.set(cache_key, {"events": events})

            # Cache the team's record summary separately
            team_record_summary = data.get("team", {}).get("recordSummary", "")
            if team_record_summary:
                self.cache_manager.set(record_summary_key, team_record_summary, ttl=3600)

            # Deep-copy before enriching so the cached object stays raw
            enriched_events = copy.deepcopy(events)
            self._enrich_events_with_records(enriched_events, team_id, team_record_summary)

            self.logger.info(f"Fetched {len(events)} events for team {team_id} season {season_year}")
            return {"events": enriched_events}
        except Exception as e:
            self.logger.error(f"Error fetching team schedule for team {team_id}: {e}")
            return None

    def _fetch_todays_games(self) -> Optional[Dict]:
        """Today's scoreboard for the live poll; all of Division I once a favourite is set.

        ESPN's default college scoreboard lists only the day's featured games,
        so a favourite outside them was never seen live -- favourites only or
        not. With favourites configured the poll asks for the whole of Division
        I (``groups=50``). Without favourites the featured list is what the
        board shows anyway, so the core's smaller shared fetch is kept.
        """
        if not self.favorite_teams:
            return super()._fetch_todays_games()
        # ESPN anchors its calendar to Eastern US time.
        now = datetime.now(pytz.timezone("America/New_York"))
        today = now.strftime("%Y%m%d")
        needs_previous_day = getattr(self, "_needs_previous_day", None)
        dates = (
            f"{(now - timedelta(days=1)).strftime('%Y%m%d')}-{today}"
            if needs_previous_day and needs_previous_day(now) else today
        )
        try:
            data = fetch_espn_scoreboard(
                self.session,
                ESPN_NCAAWB_SCOREBOARD_URL,
                params={"dates": dates, "limit": ESPN_MAX_LIMIT, "groups": _DIVISION_I_GROUP},
                headers=self.headers,
                timeout=10,
                logger=self.logger,
                cache_max_age=1,
            )
        except requests.exceptions.RequestException as e:
            self.logger.error(f"API error fetching today's Division I games: {e}")
            return None
        events = data.get("events") if isinstance(data, dict) else None
        if not isinstance(events, list):
            events = []  # ESPN can answer "events": null
        self.logger.info(f"Fetched {len(events)} Division I games for {dates}")
        return {"events": events}

    def _season_year(self) -> int:
        """ESPN names a college basketball season by the year it ENDS."""
        now = datetime.now(pytz.utc)
        return now.year + 1 if now.month >= 11 else now.year

    def _fetch_ncaaw_api_data(self, use_cache: bool = True) -> Optional[Dict]:
        """The NCAA Women's games Recent and Upcoming choose from.

        Favourite teams' full schedules, plus -- unless the board is set to
        favourites only -- the league scoreboard for the schedule window.

        The scoreboard used to be fetched only when NO favourites were set.
        With any favourite configured the pool was nothing but that team's
        schedule, so every "other" game was one of its own: the ranked /
        other-games selection had nothing to choose from, and with "Favorite
        teams only" off the board still showed only the favourite (reported
        2026-12-20). The team schedules stay because ESPN's default college
        scoreboard lists only featured games, which a small-school favourite
        may never be.
        """
        season_year = self._season_year()
        favorite_data = (
            self._fetch_favorite_schedules(season_year, use_cache)
            if self.favorite_teams else None
        )
        if self.favorite_teams and self.show_favorite_teams_only:
            # Favourites only: the league scoreboard adds nothing, because
            # Recent and Upcoming drop every non-favourite game (tournament
            # games come from _fetch_data's own merge). If the favourite
            # schedules came back empty, None is the better answer: both
            # modes keep the games they already show, where a league pool
            # filtered down to nothing would blank the board on a blip.
            return favorite_data

        league_data = self._fetch_league_window(use_cache)
        if not favorite_data:
            return league_data
        if not league_data or not league_data.get("events"):
            return favorite_data

        merged = {e.get("id"): e for e in league_data["events"] if e.get("id")}
        # The favourite's own copy wins: it carries the injected record.
        merged.update({e.get("id"): e for e in favorite_data["events"] if e.get("id")})
        self.logger.info(
            "Choosing from %d games: %d from favourite schedules, %d from the "
            "league scoreboard", len(merged), len(favorite_data["events"]),
            len(league_data["events"]),
        )
        return {"events": list(merged.values())}

    def _fetch_league_window(self, use_cache: bool = True) -> Optional[Dict]:
        """The league scoreboard for the Recent/Upcoming schedule window.

        Through core's shared ESPN scoreboard cache, which splits the range
        into requests ESPN accepts. Five minutes, as the old today-only
        fallback was, so Recent picks up finals promptly.
        """
        datestring, _ = self._schedule_window()
        try:
            data = get_espn_scoreboard(
                self.session, self.sport, self.league, datestring,
                cache_manager=self.cache_manager,
                max_age=300 if use_cache else 0,
                headers=self.headers, timeout=30, logger=self.logger,
            )
        except Exception as e:
            self.logger.error(f"Failed to fetch scoreboard for {datestring}: {e}")
            return None
        events = data.get("events") if isinstance(data, dict) else None
        if not isinstance(events, list):
            return None
        self.logger.info(f"Fetched {len(events)} events from scoreboard {datestring}")
        return {"events": events}

    def _fetch_favorite_schedules(self, season_year: int, use_cache: bool = True) -> Optional[Dict]:
        """Every favourite team's season schedule, deduplicated by event id."""
        combined_cache_key = f"{self.sport_key}_favorite_teams_schedule_{season_year}"
        
        # Check combined cache first
        if use_cache:
            cached_data = self.cache_manager.get(combined_cache_key)
            if cached_data:
                if isinstance(cached_data, dict) and "events" in cached_data:
                    self.logger.info(f"Using cached favorite teams schedule for {season_year}")
                    return cached_data
                elif isinstance(cached_data, list):
                    self.logger.info(f"Using cached favorite teams schedule (legacy format) for {season_year}")
                    return {"events": cached_data}
        
        # Fetch each favorite team's schedule
        all_events = {}
        team_ids_found = {}
        
        for team_abbr in self.favorite_teams:
            team_id = self._get_team_id(team_abbr)
            if team_id:
                team_ids_found[team_abbr] = team_id
                team_data = self._fetch_team_schedule(team_id, season_year, use_cache=use_cache)
                if team_data and "events" in team_data:
                    # Deduplicate by event ID
                    for event in team_data["events"]:
                        event_id = event.get("id")
                        if event_id:
                            all_events[event_id] = event
        
        if all_events:
            combined_data = {"events": list(all_events.values())}
            # Cache combined result
            self.cache_manager.set(combined_cache_key, combined_data)
            self.logger.info(
                f"Fetched {len(combined_data['events'])} unique events from {len(team_ids_found)} favorite teams"
            )
            return combined_data
        else:
            self.logger.warning("No events found from favorite teams' schedules")
        return None

    def _fetch_data(self) -> Optional[Dict]:
        """Fetch data using shared data mechanism or direct fetch for live."""
        if isinstance(self, NCAAWBasketballLiveManager):
            # Live mode: Use current date scoreboard (no dates parameter) to show ALL live games
            return self._fetch_todays_games()
        else:
            # Recent/Upcoming modes: Use team schedules for favorite teams
            data = self._fetch_ncaaw_api_data(use_cache=True)

            # Tournament mode: also fetch scoreboard to pick up non-favorite tournament games
            if self.tournament_mode:
                scoreboard_data = self._fetch_todays_games()
                if scoreboard_data and "events" in scoreboard_data:
                    existing_ids = set()
                    if data and "events" in data:
                        existing_ids = {e.get("id") for e in data["events"]}
                    else:
                        data = {"events": []}

                    for event in scoreboard_data["events"]:
                        event_id = event.get("id")
                        if event_id and event_id not in existing_ids:
                            # Only merge tournament games
                            comp = event.get("competitions", [{}])[0]
                            comp_type = comp.get("type", {})
                            notes = comp.get("notes", [])
                            is_tourney = comp_type.get("abbreviation") == "TRNMNT"
                            if not is_tourney and notes:
                                is_tourney = "Championship" in notes[0].get("headline", "")
                            if is_tourney:
                                data["events"].append(event)
                                existing_ids.add(event_id)

            return data


class NCAAWBasketballLiveManager(BaseNCAAWBasketballManager, BasketballLive):
    """Manager for live NCAA Women's Basketball games."""

    def __init__(self, config: Dict[str, Any], display_manager, cache_manager):
        super().__init__(config, display_manager, cache_manager)
        self.logger = logging.getLogger("NCAAWBasketballLiveManager")

        # Test mode removed - always use live data
        if False:
            self.current_game = {
                "id": "test001",
                "home_abbr": "UCONN",
                "home_id": "123",
                "away_abbr": "SCAR",
                "away_id": "456",
                "home_score": "72",
                "away_score": "68",
                "period": 2,
                "period_text": "Q2",
                "clock": "03:45",
                "home_logo_path": Path(self.logo_dir, "UCONN.png"),
                "away_logo_path": Path(self.logo_dir, "SCAR.png"),
                "is_live": True,
                "is_final": False,
                "is_upcoming": False,
                "is_halftime": False,
                "status_text": "Q2 03:45",
            }
            self.live_games = [self.current_game]
            self.logger.info("Initialized NCAAWBasketballLiveManager with test game: SCAR vs UCONN")
        else:
            self.logger.info("Initialized NCAAWBasketballLiveManager in live mode")


class NCAAWBasketballRecentManager(BaseNCAAWBasketballManager, SportsRecent):
    """Manager for recently completed NCAA Women's Basketball games."""

    def __init__(self, config: Dict[str, Any], display_manager, cache_manager):
        super().__init__(config, display_manager, cache_manager)
        self.logger = logging.getLogger("NCAAWBasketballRecentManager")
        self.logger.info(
            f"Initialized NCAAWBasketballRecentManager with {len(self.favorite_teams)} favorite teams"
        )


class NCAAWBasketballUpcomingManager(BaseNCAAWBasketballManager, SportsUpcoming):
    """Manager for upcoming NCAA Women's Basketball games."""

    def __init__(self, config: Dict[str, Any], display_manager, cache_manager):
        super().__init__(config, display_manager, cache_manager)
        self.logger = logging.getLogger("NCAAWBasketballUpcomingManager")
        self.logger.info(
            f"Initialized NCAAWBasketballUpcomingManager with {len(self.favorite_teams)} favorite teams"
        )

