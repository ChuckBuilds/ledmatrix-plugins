"""
Game Renderer for Basketball Scoreboard Plugin

Extracts game rendering logic into a reusable component for scroll display mode.
Returns PIL Images instead of updating display directly.
"""

import logging
import os
from pathlib import Path
from typing import Any, ClassVar, Dict, Optional, Tuple
from PIL import Image, ImageDraw, ImageFont

from src.common import sports_card as _card
from src.common.sports_game_renderer import SportsGameRendererMixin
from src.common.sports_card_wrappers import SportsCardWrappersMixin
from src.common.sports_font_path import resolve_font_path as _resolve_font_path

#: This plugin's own schema, for the shared font-size resolver.
_SCHEMA_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'config_schema.json')


logger = logging.getLogger(__name__)

# Pillow compatibility: Image.Resampling.LANCZOS is available in Pillow >= 9.1
# Fall back to Image.LANCZOS for older versions
try:
    RESAMPLE_FILTER = Image.Resampling.LANCZOS
except AttributeError:
    RESAMPLE_FILTER = Image.LANCZOS


class GameRenderer(SportsCardWrappersMixin, SportsGameRendererMixin):
    """
    Renders individual game cards as PIL Images for display.
    
    This class extracts the rendering logic from the sports manager classes
    to provide a reusable component for both switch and scroll display modes.
    """
    
    def __init__(
        self,
        display_width: int,
        display_height: int,
        config: Dict[str, Any],
        logo_cache: Optional[Dict[str, Image.Image]] = None,
        custom_logger: Optional[logging.Logger] = None
    ):
        """
        Initialize the GameRenderer.
        
        Args:
            display_width: Width of the display/game card
            display_height: Height of the display/game card
            config: Configuration dictionary
            logo_cache: Optional shared logo cache dictionary
            custom_logger: Optional custom logger instance
        """
        self.display_width = display_width
        self.display_height = display_height
        self.config = config
        self.logger = custom_logger or logger
        
        # Shared logo cache for performance
        self._logo_cache = logo_cache if logo_cache is not None else {}
        
        # Load fonts
        self.fonts = self._unshare_element_fonts(self._load_fonts())
        
        # Get logo directories from config
        self.logo_dirs = {
            'nba': config.get('nba', {}).get('logo_dir', 'assets/sports/nba_logos'),
            'wnba': config.get('wnba', {}).get('logo_dir', 'assets/sports/wnba_logos'),
            'ncaam': config.get('ncaam', {}).get('logo_dir', 'assets/sports/ncaa_logos'),
            'ncaaw': config.get('ncaaw', {}).get('logo_dir', 'assets/sports/ncaa_logos'),
        }
        
        # Display options - check per-league display_options in config
        # The config structure is: config[league].display_options.show_records/show_ranking
        # Enable if ANY enabled league has the option enabled
        self.show_records = False
        self.show_ranking = False
        # Per-league March Madness settings (ncaam/ncaaw can differ)
        self._march_madness_by_league: Dict[str, Dict[str, bool]] = {}
        for league_key in ('nba', 'wnba', 'ncaam', 'ncaaw'):
            league_config = config.get(league_key, {})
            if league_config.get('enabled', False):
                display_options = league_config.get('display_options', {})
                if display_options.get('show_records', False):
                    self.show_records = True
                if display_options.get('show_ranking', False):
                    self.show_ranking = True
                # March Madness settings from NCAA leagues
                if league_key in ('ncaam', 'ncaaw'):
                    march_madness = league_config.get('march_madness', {})
                    self._march_madness_by_league[league_key] = {
                        'show_seeds': march_madness.get('show_seeds', True),
                        'show_round': march_madness.get('show_round', True),
                        'show_region': march_madness.get('show_region', False),
                    }

        # Rankings cache (populated externally)
        self._team_rankings_cache: Dict[str, int] = {}

    def _get_mm_setting(self, game: Dict, setting: str, default: bool = True) -> bool:
        """Look up a per-league March Madness setting for a game."""
        league = game.get('league', '')
        league_mm = self._march_madness_by_league.get(league)
        if league_mm is not None:
            return league_mm.get(setting, default)
        return default

    def _load_fonts(self) -> Dict[str, ImageFont.FreeTypeFont]:
        """Load fonts used by the scoreboard from config or use defaults."""
        fonts = {}
        
        # Get customization config
        customization = self.config.get('customization', {})
        
        # Load fonts from config with defaults for backward compatibility
        score_config = customization.get('score_text', {})
        period_config = customization.get('period_text', {})
        team_config = customization.get('team_name', {})
        status_config = customization.get('status_text', {})
        detail_config = customization.get('detail_text', {})
        # Falls back to detail_text so a config written before this
        # setting existed keeps rendering odds exactly as it did.
        odds_config = customization.get('odds_text') or detail_config
        rank_config = customization.get('rank_text', {})
        
        try:
            fonts["score"] = self._load_custom_font(score_config, default_size=10, element_key='score_text')
            fonts["time"] = self._load_custom_font(period_config, default_size=8, element_key='period_text')
            fonts["team"] = self._load_custom_font(team_config, default_size=8, element_key='team_name')
            fonts["status"] = self._load_custom_font(status_config, default_size=6, element_key='status_text', default_font='4x6-font.ttf')
            fonts["detail"] = self._load_custom_font(detail_config, default_size=6, default_font='4x6-font.ttf', element_key='detail_text')
            fonts["odds"] = self._load_custom_font(odds_config, default_size=6, default_font='4x6-font.ttf', element_key='odds_text')
            fonts["rank"] = self._load_custom_font(rank_config, default_size=10, element_key='rank_text')
            self.logger.debug("Successfully loaded fonts from config")
        except Exception:
            self.logger.exception("Error loading fonts, using defaults")
            # Fallback to hardcoded defaults
            try:
                fonts["score"] = ImageFont.truetype(_resolve_font_path("assets/fonts/PressStart2P-Regular.ttf"), 8)
                fonts["time"] = ImageFont.truetype(_resolve_font_path("assets/fonts/PressStart2P-Regular.ttf"), 8)
                fonts["team"] = ImageFont.truetype(_resolve_font_path("assets/fonts/PressStart2P-Regular.ttf"), 8)
                fonts["status"] = ImageFont.truetype(_resolve_font_path("assets/fonts/4x6-font.ttf"), 7)
                fonts["detail"] = ImageFont.truetype(_resolve_font_path("assets/fonts/4x6-font.ttf"), 7)
                fonts["rank"] = ImageFont.truetype(_resolve_font_path("assets/fonts/PressStart2P-Regular.ttf"), 8)
            except IOError:
                self.logger.warning("Fonts not found, using default PIL font.")
                default_font = ImageFont.load_default()
                fonts = {k: default_font for k in ["score", "time", "team", "status", "detail", "rank"]}
        
        return fonts
    

    #: Sizes each pixel font renders crisply at. Off the grid the glyphs are
    #: anti-aliased, and on an LED matrix a part-lit pixel reads as a dim
    #: lamp rather than a soft edge.
    _FONT_PIXEL_GRID = {
        'PressStart2P-Regular.ttf': 8,   # crisp at 8, 16, 24, 32, 40
        '4x6-font.ttf': 7,               # crisp at 7, 14, 21, 28, 35
    }

    #: baseball-scoreboard's schema offers font FAMILY ALIASES rather than
    #: filenames, and a config saved through the web UI stores the alias. Kept
    #: out of _FONT_PIXEL_GRID so that table stays a map of real files.
    _FONT_NAME_ALIASES = {
        'press_start': 'PressStart2P-Regular.ttf',
        'four_by_six': '4x6-font.ttf',
    }

    def _schema_font_size(self, element_key):
        """Delegates to src.common.sports_card, shared by every scoreboard."""
        return _card.schema_font_size(_SCHEMA_PATH, element_key)

    def _resolve_font_size(self, element_config, element_key, default_size, font_name):
        """Delegates to src.common.sports_card, shared by every scoreboard."""
        return _card.resolve_font_size(_SCHEMA_PATH, element_config, element_key,
                                       default_size, font_name,
                                       self._FONT_NAME_ALIASES, self._FONT_PIXEL_GRID)

    def _load_custom_font(self, element_config: Dict[str, Any], default_size: int = 8, default_font: str = 'PressStart2P-Regular.ttf', element_key=None) -> ImageFont.FreeTypeFont:
        """Load a custom font from an element configuration dictionary."""
        font_name = element_config.get('font', default_font)
        # Resolve a family alias to its filename BEFORE the path is built.
        # The grid table understands aliases, so a configured
        # "four_by_six" was sized on the 4x6 grid (7px) while the path
        # lookup used the raw alias, missed, and fell back to
        # PressStart2P -- rendering 7px on an 8px grid, anti-aliased.
        font_name = self._FONT_NAME_ALIASES.get(font_name, font_name)
        font_size = self._resolve_font_size(
            element_config, element_key, default_size, font_name)
        font_path = _resolve_font_path(os.path.join('assets', 'fonts', font_name))
        
        try:
            if os.path.exists(font_path):
                if font_path.lower().endswith('.ttf'):
                    return ImageFont.truetype(font_path, font_size)
                elif font_path.lower().endswith('.bdf'):
                    try:
                        return ImageFont.truetype(font_path, font_size)
                    except Exception:
                        self.logger.warning(f"Could not load BDF font {font_name}, using default")
        except Exception:
            self.logger.exception(f"Error loading font {font_name}")
        
        # Fallback to default font
        default_font_path = _resolve_font_path(os.path.join('assets', 'fonts', 'PressStart2P-Regular.ttf'))
        try:
            if os.path.exists(default_font_path):
                return ImageFont.truetype(default_font_path, font_size)
        except Exception as e:
            # Say so. Reaching PIL's built-in face means this element will
            # not match the panel's pixel grid, which reads as a rendering
            # bug rather than a missing font file.
            self.logger.warning(
                "Fallback font %s failed to load (%s: %s)",
                default_font_path, type(e).__name__, e)
        
        self.logger.warning(
            "No usable font found; using PIL's built-in face, which will "
            "not be pixel-crisp")
        return ImageFont.load_default()
    
    def preload_logos(self, games: list, logo_dir: Path) -> None:
        """
        Pre-load team logos for all games to improve scroll performance.
        
        Args:
            games: List of game dictionaries
            logo_dir: Path to logo directory
        """
        for game in games:
            league = game.get('league', 'nba')
            for team_key in ['home_abbr', 'away_abbr']:
                abbr = game.get(team_key, '')
                if abbr:
                    # Use league+abbrev as cache key to avoid cross-league collisions
                    cache_key = self._logo_cache_key(f"{league}:{abbr}")
                    if cache_key not in self._logo_cache:
                        logo_path = game.get(f'{team_key.replace("abbr", "logo_path")}', '')
                        if logo_path:
                            logo = self._load_and_resize_logo(abbr, logo_path, league)
                            if logo:
                                self._remember_logo(cache_key, logo)
        
        self.logger.debug(f"Preloaded {len(self._logo_cache)} team logos")
    
    #: Decoded logos to keep (ported from core #559). Higher than SportsCore's
    #: 64 because this cache is keyed per league AND logo slot, and one
    #: Vegas strip can span four leagues' slates.
    _LOGO_CACHE_MAX = 128

    def _cached_logo(self, key: str) -> Optional[Image.Image]:
        """A cached logo, marked most recently used, or None."""
        cache = self._logo_cache
        logo = cache.get(key)
        if logo is not None:
            self._touch_logo(key, logo)
        return logo

    def _touch_logo(self, key: str, logo: Image.Image) -> None:
        # The cache may be handed in by the scroll display as a plain dict,
        # which keeps insertion order but has no move_to_end.
        cache = self._logo_cache
        if hasattr(cache, "move_to_end"):
            cache.move_to_end(key)
        else:
            cache.pop(key, None)
            cache[key] = logo

    def _remember_logo(self, key: str, logo: Image.Image) -> None:
        """Store a logo and evict the least recently used past the cap."""
        cache = self._logo_cache
        cache[key] = logo
        self._touch_logo(key, logo)
        while len(cache) > self._LOGO_CACHE_MAX:
            cache.pop(next(iter(cache)), None)

    def _load_and_resize_logo(
        self, 
        team_abbrev: str, 
        logo_path: Path, 
        league: str = 'nba'
    ) -> Optional[Image.Image]:
        """
        Load and resize a team logo with caching.
        
        Args:
            team_abbrev: Team abbreviation (e.g., 'LAL', 'GSW')
            logo_path: Path to the logo file
            league: League identifier (e.g., 'nba', 'wnba', 'ncaam', 'ncaaw')
            
        Returns:
            PIL Image of the logo, or None if loading failed
        """
        # Use league+abbrev as cache key to avoid cross-league collisions
        # Read with the key the writes use. This tested the unscoped
        # "<league>:<abbr>" while every store used the slot-scoped form, so the
        # guard never matched and each card re-decoded its source PNGs.
        cache_key = self._logo_cache_key(f"{league}:{team_abbrev}")
        cached = self._cached_logo(cache_key)
        if cached is not None:
            return cached
        
        try:
            # Try to load from path
            if logo_path and os.path.exists(logo_path):
                with Image.open(logo_path) as img:
                    if img.mode != "RGBA":
                        img = img.convert("RGBA")

                    # Crop transparent padding then scale so ink fills display_height.
                    # thumbnail into a display_height square box preserves aspect ratio
                    # and prevents wide logos from exceeding their half-card slot.
                    bbox = img.getbbox()
                    if bbox:
                        img = img.crop(bbox)
                    img.thumbnail((self._logo_slot_width(), self.display_height), resample=RESAMPLE_FILTER)

                    # Copy before context manager closes file handle
                    logo = img.copy()

                self._remember_logo(cache_key, logo)
                return logo
            else:
                # Try to load from league-specific logo directory
                logo_dir = Path(self.logo_dirs.get(league, 'assets/sports/nba_logos'))
                logo_file = logo_dir / f"{team_abbrev}.png"
                if logo_file.exists():
                    with Image.open(logo_file) as img:
                        if img.mode != "RGBA":
                            img = img.convert("RGBA")

                        bbox = img.getbbox()
                        if bbox:
                            img = img.crop(bbox)
                        img.thumbnail((self._logo_slot_width(), self.display_height), resample=RESAMPLE_FILTER)

                        # Copy before context manager closes file handle
                        logo = img.copy()

                    self._remember_logo(cache_key, logo)
                    return logo
                else:
                    self.logger.debug(f"Logo not found at {logo_path} or {logo_file}")
                    return None

        except Exception:
            self.logger.exception(f"Error loading logo for {team_abbrev} (league: {league})")
            return None
    
    #: Which customization element owns each loaded face. The font loader
    #: already picks each face from exactly that element (element_key=), so
    #: resolving the colour from the face keeps the two in step by
    #: construction, rather than by every draw site remembering to agree.
    _ELEMENT_FOR_FONT: ClassVar[Dict[str, str]] = {
        "odds": "odds_text",
        "score": "score_text",
        "time": "period_text",
        "team": "team_name",
        "status": "status_text",
        "detail": "detail_text",
        "rank": "rank_text",
    }

    def _missing_logo(self, abbr: str, max_width: Optional[int] = None,
                      max_height: Optional[int] = None) -> Image.Image:
        """Stand-in for a team logo that is not on disk: the abbreviation.

        A missing badge used to replace the whole card with one line of text
        ("AWAY@HOME" or "Logo Error"), hiding the score, clock and status with
        it (LEDMatrix #808) -- and the scroll and Vegas cards never fetch a
        logo themselves, so on a board that only scrolls, a team without a
        shipped logo never showed a real card. The card now draws as usual
        with the abbreviation in the logo's place. Drawn in memory only and
        cropped to the text, so the card's own centring places it; the
        background fetch writes the real logo (or core's placeholder) and the
        next draw picks that up.

        ``max_width`` / ``max_height`` bound it, by default the logo slot and
        the card height.
        """
        text = abbr or "?"
        # Fit the logo's slot. On a 64px panel the slot is about 8px (the
        # centre keeps room for the score), narrower than any abbreviation on
        # one line, and text wider than the slot runs off the edge and into
        # the score. So: the team font if it fits, then a smaller font, then
        # the narrowest font one letter per line, and only then fewer letters.
        slot = max(1, int(max_width or self._logo_slot_width()) - 2)
        tall = max(1, int(max_height or self.display_height) - 2)
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        fonts = [self.fonts[k] for k in ("team", "status", "detail") if self.fonts.get(k)]

        def size(line, f):
            box = probe.textbbox((0, 0), line, font=f)
            return box[2] - box[0], box[3] - box[1]

        lines = [text]
        font = None
        for candidate in fonts:
            w, h = size(text, candidate)
            if w <= slot and h <= tall:
                font = candidate
                break
        if font is None:
            # Stacked: the font whose widest letter is narrowest, so a
            # custom-sized font (a 16px status font, say) is not the one
            # stretched past an 8px slot.
            font = min(fonts, key=lambda f: max(size(c, f)[0] for c in text))
            line_h = max(size(c, font)[1] for c in text) + 1
            lines = list(text[:max(1, tall // max(1, line_h))])
        boxes = [probe.textbbox((0, 0), line, font=font) for line in lines]
        line_h = max(b[3] - b[1] for b in boxes) + (1 if len(lines) > 1 else 0)
        width = max(b[2] - b[0] for b in boxes)
        # One pixel each side for the outline.
        img = Image.new("RGBA", (max(1, width + 2), max(1, line_h * len(lines) + 2)), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.fontmode = "1"  # Pixel fonts on an LED panel: 1-bit text so every lit pixel is fully lit (no AA fringe).
        for i, (line, (left, top, right, _)) in enumerate(zip(lines, boxes)):
            x = 1 - left + (width - (right - left)) // 2
            self._draw_text_with_outline(draw, line, (x, 1 - top + i * line_h), font)
        return img

    def _draw_text_with_outline(
        self, 
        draw: ImageDraw.Draw, 
        text: str, 
        position: Tuple[int, int], 
        font: ImageFont.FreeTypeFont, 
        fill: Optional[Tuple[int, int, int]] = None, 
        outline_color: Tuple[int, int, int] = (0, 0, 0)
    ) -> None:
        """Draw text with a black outline for better readability."""
        # Disable anti-aliasing: pixel/bitmap fonts (e.g. PressStart2P) get
        # anti-aliased into dim partial-lit pixels on a 1:1 LED matrix, muddying
        # glyphs. 1-bit mode keeps strokes crisp.
        # Defaults to the configured colour for whichever element owns
        # this face rather than to white, so customization.<element>.text_color
        # reaches every draw. The schema has offered those pickers all along
        # and they only ever changed the font. An explicit fill still wins:
        # the odds colours and the favourite-result score tint mean something
        # the palette does not.
        if fill is None:
            fill = self._font_color(font)
        draw.fontmode = "1"
        x, y = position
        for dx, dy in [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]:
            draw.text((x + dx, y + dy), text, font=font, fill=outline_color)
        draw.text((x, y), text, font=font, fill=fill)
    
    # ------------------------------------------------------------------
    # Favorite-team result colors for finished games.
    #
    # This is the scroll/Vegas path, and it is where the setting earns its
    # keep: a series against the same opponent scrolls past as several
    # near-identical cards, so tinting the final score green or red is the
    # only quick way to tell a win from a loss. Off by default -- the score
    # keeps the color it has today until the user opts in.
    # ------------------------------------------------------------------

    FAVORITE_RESULT_COLOR_DEFAULTS: ClassVar[Dict[str, Tuple[int, int, int]]] = {
        "win": (0, 255, 0),
        "loss": (255, 0, 0),
        "tie": (255, 200, 0),
    }

    def render_game_card(
        self, 
        game: Dict[str, Any], 
        game_type: str = "live"
    ) -> Image.Image:
        """
        Render a single game card as a PIL Image.
        
        Args:
            game: Game dictionary with team info, scores, status, etc.
            game_type: Type of game - 'live', 'recent', or 'upcoming'
            
        Returns:
            PIL Image of the rendered game card
        """
        # Create base image
        main_img = Image.new('RGBA', (self.display_width, self.display_height), (0, 0, 0, 255))
        overlay = Image.new('RGBA', (self.display_width, self.display_height), (0, 0, 0, 0))
        draw_overlay = ImageDraw.Draw(overlay)
        draw_overlay.fontmode = "1"  # Pixel fonts on an LED panel: 1-bit text so every lit pixel is fully lit (no AA fringe).
        
        # Get league for logo directory
        league = game.get('league', 'nba')
        logo_dir = Path(self.logo_dirs.get(league, 'assets/sports/nba_logos'))
        
        # Get team info - support flat format from sports.py game dicts
        home_abbr = game.get('home_abbr', '')
        away_abbr = game.get('away_abbr', '')

        # Get logo paths from game data, otherwise construct from logo_dir
        home_logo_path = game.get('home_logo_path', logo_dir / f"{home_abbr}.png")
        away_logo_path = game.get('away_logo_path', logo_dir / f"{away_abbr}.png")
        
        # Load logos (using league+abbrev for cache key)
        home_logo = self._load_and_resize_logo(
            home_abbr,
            home_logo_path,
            league
        )
        away_logo = self._load_and_resize_logo(
            away_abbr,
            away_logo_path,
            league
        )
        
        if not home_logo:
            home_logo = self._missing_logo(home_abbr)
        if not away_logo:
            away_logo = self._missing_logo(away_abbr)
        
        center_y = self.display_height // 2
        
        # Draw logos — each centered within a slot on its side; cap at half the card
        # width so home_slot_start stays non-negative on square/tall displays
        logo_slot = self._logo_slot_width()
        away_x = ((logo_slot - away_logo.width) // 2
                  + self._layout_offset('away_logo', 'x_offset'))
        away_y = (center_y - (away_logo.height // 2)
                  + self._layout_offset('away_logo', 'y_offset'))
        main_img.paste(away_logo, (away_x, away_y), away_logo)

        home_slot_start = self.display_width - logo_slot
        home_x = (home_slot_start + (logo_slot - home_logo.width) // 2
                  + self._layout_offset('home_logo', 'x_offset'))
        home_y = (center_y - (home_logo.height // 2)
                  + self._layout_offset('home_logo', 'y_offset'))
        main_img.paste(home_logo, (home_x, home_y), home_logo)
        
        # Draw scores (centered) — only once a game has started. Upcoming games
        # have no score, so the extractor's 0-0 was pure noise.
        if game_type in ("live", "recent"):
            home_score = str(game.get("home_score", "0"))
            away_score = str(game.get("away_score", "0"))
            score_text = f"{away_score}-{home_score}"
            score_width = draw_overlay.textlength(score_text, font=self.fonts['score'])
            score_x = ((self.display_width - score_width) // 2
                       + self._layout_offset('score', 'x_offset'))
            score_y = ((self.display_height // 2) - 3
                       + self._layout_offset('score', 'y_offset'))
            self._draw_text_with_outline(
                draw_overlay, score_text, (score_x, score_y), self.fonts['score'],
                fill=self._score_color_for(game, game_type)
            )
        elif game_type == "upcoming":
            self._draw_upcoming_center(draw_overlay, game)

        # Draw period/status based on game type
        if game_type == "live":
            self._draw_live_game_status(draw_overlay, game)
        elif game_type == "recent":
            self._draw_recent_game_status(draw_overlay, game)
        elif game_type == "upcoming":
            self._draw_upcoming_game_status(draw_overlay, game)
        
        # Draw records, rankings, or tournament seeds if enabled
        show_tourney_seeds = game.get("is_tournament", False) and self._get_mm_setting(game, 'show_seeds')
        if self.show_records or self.show_ranking or show_tourney_seeds:
            self._draw_records_or_rankings(draw_overlay, game)

        # Draw odds if available
        if game.get('odds'):
            self._draw_dynamic_odds(draw_overlay, game['odds'])

        # Composite the overlay onto main image
        main_img = Image.alpha_composite(main_img, overlay)
        return main_img.convert('RGB')
    
    def _draw_live_game_status(self, draw: ImageDraw.Draw, game: Dict) -> None:
        """Draw status elements for a live basketball game."""
        # Period and Clock (Top center) - use flat game dict format from sports.py
        period_text = game.get('period_text', '')
        clock = game.get('clock', '')

        if game.get('is_halftime'):
            period_clock_text = "Halftime"
        elif period_text and clock:
            period_clock_text = f"{period_text} {clock}".strip()
        else:
            period_clock_text = game.get('status_text', '')

        # Prepend tournament round for March Madness games
        if self._get_mm_setting(game, 'show_round') and game.get("is_tournament") and game.get("tournament_round"):
            candidate = f"{game['tournament_round']} {period_clock_text}"
            candidate_width = draw.textlength(candidate, font=self.fonts['time'])
            if candidate_width <= self.display_width - 40:
                period_clock_text = candidate

        status_width = draw.textlength(period_clock_text, font=self.fonts['time'])
        status_x = (self.display_width - status_width) // 2
        status_y = 1
        self._draw_text_with_outline(draw, period_clock_text, (status_x, status_y), self.fonts['time'])
    
    def _draw_recent_game_status(self, draw: ImageDraw.Draw, game: Dict) -> None:
        """Draw status elements for a recently completed basketball game."""
        # Final status (Top center) - prepend round for tournament games
        status_text = game.get("period_text", "Final")
        if self._get_mm_setting(game, 'show_round') and game.get("is_tournament") and game.get("tournament_round"):
            candidate = f"{game['tournament_round']} {status_text}"
            if draw.textlength(candidate, font=self.fonts['time']) <= self.display_width - 40:
                status_text = candidate
        status_width = draw.textlength(status_text, font=self.fonts['time'])
        status_x = (self.display_width - status_width) // 2
        status_y = 1
        self._draw_text_with_outline(draw, status_text, (status_x, status_y), self.fonts['time'])
        
        # Game date (Bottom center)
        game_date = game.get("game_date", "")
        if game_date:
            date_width = draw.textlength(game_date, font=self.fonts['detail'])
            date_x = (self.display_width - date_width) // 2
            date_y = self.display_height - 7
            self._draw_text_with_outline(draw, game_date, (date_x, date_y), self.fonts['detail'])
    
    # ------------------------------------------------------------------
    # Card options -- config["scroll_card"], plus the shared
    # customization.layout offsets and per-element colours.
    #
    # The center-gap keys size this renderer's cards alone; they are read by
    # SportsGameRendererMixin, which owns the geometry those keys drive. The
    # rest -- upcoming_center, vs_text, the date and time formats -- are also
    # read by
    # sports.py's full-screen scorebug (SportsCore._draw_upcoming_center_switch
    # and friends, gated there on switch_upcoming_center), so those two copies
    # have to stay in step: a change to the formatting rules here needs the
    # same change there, or the ticker and the scoreboard disagree.
    # ------------------------------------------------------------------
    _MONTH_ABBR: ClassVar[Tuple[str, ...]] = (
        "Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    )
    _WEEKDAY_ABBR: ClassVar[Tuple[str, ...]] = (
        "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun",
    )

    #: Widest score the centre strip is sized to hold. Basketball totals routinely pass 100, so the strip is sized for a
    #: three-digit score.
    #: The reserve is a fixed width so the strip does not jitter between
    #: cards, so it has to assume the worst case rather than measure the
    #: score in hand.
    _SCORE_PROBE: ClassVar[str] = "000-000"

    def _get_layout_offset(self, element: str, axis: str, default: int = 0) -> int:
        """Get layout offset for a specific element and axis from config."""
        try:
            layout_config = self.config.get('customization', {}).get('layout', {})
            element_config = layout_config.get(element, {})
            offset_value = element_config.get(axis, default)
            if offset_value is None:
                return default
            if isinstance(offset_value, (int, float)):
                return int(offset_value)
            # Handle string values (e.g. "2.0" from config)
            try:
                return int(float(offset_value))
            except (ValueError, TypeError):
                self.logger.warning(f"Invalid layout offset for {element}.{axis}: '{offset_value}', using default {default}")
                return default
        except (TypeError, ValueError):
            return default

    def _odds_color(self) -> Tuple[int, int, int]:
        """Colour for the odds text; the green it always drew unless configured.

        Guarded with getattr because not every class that reaches
        _draw_dynamic_odds carries the element-colour helper -- the plugins'
        own test harnesses build minimal manager objects, and a bare
        AttributeError here is swallowed by the surrounding except, which
        drops the odds off the card instead of failing loudly.
        """
        getter = getattr(self, "_element_color", None)
        if getter is None:
            return (0, 255, 0)
        try:
            return getter("odds_text", (0, 255, 0))
        except Exception:
            return (0, 255, 0)

    def _draw_dynamic_odds(self, draw: ImageDraw.Draw, odds: Dict[str, Any]) -> None:
        """Draw odds with dynamic positioning and user-configurable offsets."""
        try:
            if not odds:
                return

            home_team_odds = odds.get("home_team_odds", {})
            away_team_odds = odds.get("away_team_odds", {})
            home_spread = home_team_odds.get("spread_odds")
            away_spread = away_team_odds.get("spread_odds")

            # Get top-level spread as fallback
            top_level_spread = odds.get("spread")
            if top_level_spread is not None:
                if home_spread is None or home_spread == 0.0:
                    home_spread = top_level_spread
                if away_spread is None:
                    away_spread = -top_level_spread if isinstance(
                        top_level_spread, (int, float)) else None

            # Determine favored team
            home_favored = home_spread is not None and isinstance(home_spread, (int, float)) and home_spread < 0
            away_favored = away_spread is not None and isinstance(away_spread, (int, float)) and away_spread < 0

            favored_spread = None
            favored_side = None

            if home_favored:
                favored_spread = home_spread
                favored_side = "home"
            elif away_favored:
                favored_spread = away_spread
                favored_side = "away"

            odds_x_offset = self._get_layout_offset('odds', 'x_offset')
            odds_y_offset = self._get_layout_offset('odds', 'y_offset')

            # Both labels are anchored to the edges of this row and the card
            # centres its time text on the same row, so on a narrow Vegas game
            # card (pinned to 128px whatever the panel width) they overprint.
            # Budget each side against the widest time string the centre can
            # hold, in the font the renderer will use.
            font = self.fonts.get("odds") or self.fonts["detail"]
            time_font = self.fonts.get("time", font)
            centre_reserve = draw.textlength("12:00 PM", font=time_font)
            side_budget = max(0.0, (self.display_width - centre_reserve) / 2)

            # Show the negative spread
            if favored_spread is not None:
                spread_text = str(favored_spread)
                spread_width = draw.textlength(spread_text, font=font)

                if spread_width <= side_budget:
                    if favored_side == "home":
                        # -1 keeps the outline stroke inside the canvas.
                        spread_x = (self.display_width - spread_width - 1
                                    + odds_x_offset)
                    else:
                        spread_x = 0 + odds_x_offset
                    spread_y = 0 + odds_y_offset

                    self._draw_text_with_outline(draw, spread_text, (spread_x, spread_y), font, fill=self._odds_color())

            # Show over/under on opposite side
            over_under = odds.get("over_under")
            if over_under is not None and isinstance(over_under, (int, float)):
                ou_text = f"O/U: {over_under}"

                # The longer label gives way on a narrow card; the spread is
                # the more useful number and is kept.
                if draw.textlength(ou_text, font=font) > side_budget:
                    return
                ou_width = draw.textlength(ou_text, font=font)

                if favored_side == "home":
                    ou_x = 0 + odds_x_offset
                elif favored_side == "away":
                    ou_x = self.display_width - ou_width + odds_x_offset
                else:
                    # No favourite: anchor to the same left edge the
                    # home-favoured case uses. Centring put it on top of the
                    # status text, which the card also centres on this row --
                    # "Final" and "O/U: 47.5" rendered through each other. It
                    # is also the assumption the side budget above is measured
                    # against, which only holds for an edge-anchored label.
                    ou_x = 0 + odds_x_offset
                ou_y = 0 + odds_y_offset

                self._draw_text_with_outline(draw, ou_text, (ou_x, ou_y), font, fill=self._odds_color())
                
        except Exception:
            self.logger.exception("Error drawing odds")
    
    def _draw_records_or_rankings(self, draw: ImageDraw.Draw, game: Dict) -> None:
        """Draw team records, rankings, or tournament seeds."""
        record_font = getattr(self, '_record_font', None)
        if record_font is None:
            try:
                record_font = ImageFont.truetype(_resolve_font_path("assets/fonts/4x6-font.ttf"), 7)
            except OSError:
                record_font = ImageFont.load_default()
            self._record_font = record_font

        # Get team info - support both flat format (from sports.py) and nested format
        away_abbr = game.get('away_abbr', '')
        home_abbr = game.get('home_abbr', '')
        away_record = game.get('away_record', '')
        home_record = game.get('home_record', '')

        record_bbox = draw.textbbox((0, 0), "0-0", font=record_font)
        record_height = record_bbox[3] - record_bbox[1]
        record_y = self.display_height - record_height - 4

        # Away team info
        if away_abbr:
            away_text = self._get_team_display_text(away_abbr, away_record, game, "away")
            if away_text:
                away_record_x = 3
                self._draw_text_with_outline(draw, away_text, (away_record_x, record_y), record_font)

        # Home team info
        if home_abbr:
            home_text = self._get_team_display_text(home_abbr, home_record, game, "home")
            if home_text:
                home_record_bbox = draw.textbbox((0, 0), home_text, font=record_font)
                home_record_width = home_record_bbox[2] - home_record_bbox[0]
                home_record_x = self.display_width - home_record_width - 3
                self._draw_text_with_outline(draw, home_text, (home_record_x, record_y), record_font)

    def _get_team_display_text(self, abbr: str, record: str, game: Optional[Dict] = None, side: str = "") -> str:
        """Get the display text for a team (seed, ranking, or record)."""
        # Tournament seeds take priority over AP rankings
        if game and game.get("is_tournament") and self._get_mm_setting(game, 'show_seeds'):
            seed = game.get(f"{side}_seed", 0)
            if seed > 0:
                return f"({seed})"

        if self.show_ranking and self.show_records:
            rank = self._team_rankings_cache.get(abbr, 0)
            if rank > 0:
                return f"#{rank}"
            return record
        elif self.show_ranking:
            rank = self._team_rankings_cache.get(abbr, 0)
            if rank > 0:
                return f"#{rank}"
            return ''
        elif self.show_records:
            return record
        return ''
