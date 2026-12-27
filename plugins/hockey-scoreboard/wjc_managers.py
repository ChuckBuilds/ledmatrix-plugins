import logging
from pathlib import Path
from typing import Any, Dict

from data_sources import IIHFDataSource
from hockey import HockeyLive
from hockeytech_managers import BaseHockeyTechManager
from sports import SportsRecent, SportsUpcoming


#: Country flags, shipped with the plugin (128 px, padded to a square: a flag
#: trimmed to its edges scales to the panel height and fills it). One missing
#: here is downloaded into the same folder from the URL the data source names.
WJC_LOGO_DIR = Path(__file__).resolve().parent / "assets" / "wjc_logos"


class BaseWJCManager(BaseHockeyTechManager):
    """Base class for IIHF World Junior Championship managers (IIHF feed)."""

    FEED_NAME = "IIHF"

    def __init__(
        self,
        config: Dict[str, Any],
        display_manager,
        cache_manager,
    ):
        self.logger = logging.getLogger("WJC")
        super().__init__(
            config=config,
            display_manager=display_manager,
            cache_manager=cache_manager,
            logger=self.logger,
            sport_key="wjc",
        )
        self.logo_dir = WJC_LOGO_DIR
        self.logger.info(
            f"Initialized WJC manager with display dimensions: {self.display_width}x{self.display_height}"
        )
        self.logger.info(f"Logo directory: {self.logo_dir}")

    def _make_data_source(self, logger: logging.Logger):
        return IIHFDataSource(logger)

    def _load_and_resize_logo(self, *args, **kwargs):
        """Keep each flag to its own half of the panel. A crest may reach past
        the middle because its edges are transparent; a flag is a solid block,
        and on a panel under 3:1 the away one covered most of the other."""
        logo = super()._load_and_resize_logo(*args, **kwargs)
        half = self.display_width // 2 + self._LOGO_EDGE_BLEED_PX
        if logo is not None and logo.width > half:
            logo.thumbnail((half, logo.height))  # in place, so the cache keeps it
        return logo


class WJCLiveManager(BaseWJCManager, HockeyLive):
    """Manager for live WJC games."""

    def __init__(
        self,
        config: Dict[str, Any],
        display_manager,
        cache_manager,
    ):
        super().__init__(config, display_manager, cache_manager)
        self.logger = logging.getLogger("WJCLiveManager")

        if self.test_mode:
            self.current_game = {
                "id": "wjc-test",
                "home_abbr": "CAN",
                "away_abbr": "USA",
                "home_score": "2",
                "away_score": "1",
                "period": 2,
                "period_text": "P2",
                "home_id": "CAN",
                "away_id": "USA",
                "clock": "12:34",
                "home_logo_path": Path(self.logo_dir, "CAN.png"),
                "away_logo_path": Path(self.logo_dir, "USA.png"),
                "game_time": "7:00 PM",
                "game_date": "Dec 31",
                "is_live": True,
                "is_final": False,
                "is_upcoming": False,
            }
            self.live_games = [self.current_game]
            self.logger.info("Initialized WJCLiveManager with test game: USA vs CAN")
        else:
            self.logger.info("Initialized WJCLiveManager in live mode")


class WJCRecentManager(BaseWJCManager, SportsRecent):
    """Manager for recently completed WJC games."""

    def __init__(
        self,
        config: Dict[str, Any],
        display_manager,
        cache_manager,
    ):
        super().__init__(config, display_manager, cache_manager)
        self.logger = logging.getLogger("WJCRecentManager")
        self.logger.info(
            f"Initialized WJCRecentManager with {len(self.favorite_teams)} favorite teams"
        )


class WJCUpcomingManager(BaseWJCManager, SportsUpcoming):
    """Manager for upcoming WJC games."""

    def __init__(
        self,
        config: Dict[str, Any],
        display_manager,
        cache_manager,
    ):
        super().__init__(config, display_manager, cache_manager)
        self.logger = logging.getLogger("WJCUpcomingManager")
        self.logger.info(
            f"Initialized WJCUpcomingManager with {len(self.favorite_teams)} favorite teams"
        )
