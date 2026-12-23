from typing import Dict, Any, Optional
import logging
import re
from PIL import Image, ImageDraw, ImageFont
from sports import SportsCore, SportsLive
from data_sources import ESPNDataSource

class Basketball(SportsCore):
    """Base class for basketball sports with common functionality."""

    def __init__(self, config: Dict[str, Any], display_manager, cache_manager, logger: logging.Logger, sport_key: str):
        super().__init__(config, display_manager, cache_manager, logger, sport_key)
        self.data_source = ESPNDataSource(logger)
        self.sport = "basketball"

    def _fetch_team_record(self, team_id: str) -> str:
        """Fetch a team's current overall record from the ESPN team endpoint."""
        cache_key = f"{self.sport_key}_team_record_{team_id}"
        cached = self.cache_manager.get(cache_key, max_age=3600)
        if cached and isinstance(cached, str):
            return cached

        try:
            url = f"https://site.api.espn.com/apis/site/v2/sports/{self.sport}/{self.league}/teams/{team_id}"
            response = self.session.get(url, headers=self.headers, timeout=10)
            response.raise_for_status()
            team_data = response.json().get("team", {})
            record_items = team_data.get("record", {}).get("items", [])
            for item in record_items:
                if item.get("type") == "total":
                    record = item.get("summary", "")
                    if record:
                        self.cache_manager.set(cache_key, record, ttl=3600)
                        return record
        except Exception as e:
            self.logger.debug(f"Could not fetch record for team {team_id}: {e}")
        return ""

    def _enrich_events_with_records(self, events: list, team_id: str, team_record_summary: str) -> None:
        """Inject missing team records into competitor objects.

        The ESPN team-schedule API omits per-competitor records for upcoming
        games.  This fills them in using *team_record_summary* (from the
        schedule response metadata) for the queried team and an on-demand
        fetch for opponents.
        """
        if not team_record_summary:
            return
        for event in events:
            competitions = event.get("competitions", [])
            if not competitions:
                continue
            for comp in competitions[0].get("competitors", []):
                if not comp.get("records") and not comp.get("record"):
                    if str(comp.get("id")) == str(team_id):
                        comp["record"] = [{"displayValue": team_record_summary, "type": "total"}]
                    else:
                        opp_id = comp.get("id")
                        if opp_id:
                            opp_record = self._fetch_team_record(opp_id)
                            if opp_record:
                                comp["record"] = [{"displayValue": opp_record, "type": "total"}]

    def _tournament_details(self, competition: Dict, home_team: Dict, away_team: Dict) -> Dict:
        """March Madness metadata: whether this is a tournament game, its
        round and region (from the notes headline) and the two seeds (1-16,
        else 0)."""
        is_tournament = competition.get("type", {}).get("abbreviation") == "TRNMNT"

        # Also detect via notes headline as fallback
        notes = competition.get("notes", [])
        tournament_round = ""
        tournament_region = ""
        if notes:
            headline = notes[0].get("headline", "")
            if "Championship" in headline:
                is_tournament = True
            # Parse round/region from notes for all tournament games
            if is_tournament and headline:
                tournament_round = self._parse_tournament_round(headline)
                tournament_region = self._parse_tournament_region(headline)

        # Extract seed from curatedRank during tournament
        home_seed = 0
        away_seed = 0
        if is_tournament:
            home_seed = home_team.get("curatedRank", {}).get("current", 0)
            away_seed = away_team.get("curatedRank", {}).get("current", 0)
            # Only valid tournament seeds are 1-16
            if not 1 <= home_seed <= 16:
                home_seed = 0
            if not 1 <= away_seed <= 16:
                away_seed = 0

        return {
            "is_tournament": is_tournament,
            "tournament_round": tournament_round,
            "tournament_region": tournament_region,
            "home_seed": home_seed,
            "away_seed": away_seed,
        }

    def _extract_game_details(self, game_event: Dict) -> Optional[Dict]:
        """Extract relevant game details from ESPN Basketball API response."""
        details, home_team, away_team, status, situation = self._extract_game_details_common(game_event)
        if details is None or home_team is None or away_team is None or status is None:
            return
        try:
            self._ensure_team_logos(details)
            # Format period/quarter for basketball
            period = status.get("period", 0)
            period_text = ""
            status_state = status["type"]["state"]
            # Halftime first: ESPN sends state "in" with STATUS_HALFTIME, and the
            # break reads "HALF" in every sport, never a period or a clock.
            if details.get("is_halftime"):
                period_text = "HALF"
            elif status_state == "in":
                if period == 0:
                    period_text = "Start"
                elif 1 <= period <= 4:
                    period_text = f"Q{period}"
                else:
                    period_text = f"OT{period - 4}"
            elif status_state == "post" and not details.get("is_final", True):
                # Postponed / cancelled / suspended: ESPN files these under
                # "post" too, but they were never played to a final.
                period_text = (status["type"].get("shortDetail")
                               or status["type"].get("description") or "")
            elif status_state == "post":
                if period > 4:
                    period_text = "Final/OT"
                else:
                    period_text = "Final"
            elif status_state == "pre":
                period_text = details.get("game_time", "")

            details.update({
                "period": period,
                "period_text": period_text,
                "clock": status.get("displayClock", "0:00"),
                **self._tournament_details((game_event.get("competitions") or [{}])[0],
                                           home_team, away_team),
            })

            # Basic validation
            if not details['home_abbr'] or not details['away_abbr']:
                self.logger.warning(f"Missing team abbreviation in event: {details['id']}")
                return None

            self.logger.debug(f"Extracted: {details['away_abbr']}@{details['home_abbr']}, Status: {status['type']['name']}, Live: {details['is_live']}, Final: {details['is_final']}, Upcoming: {details['is_upcoming']}")

            return details
        except Exception as e:
            self.logger.error(f"Error extracting game details: {e} from event: {game_event.get('id')}", exc_info=True)
            return None

class BasketballLive(Basketball, SportsLive):
    def __init__(self, config: Dict[str, Any], display_manager, cache_manager, logger: logging.Logger, sport_key: str):
        super().__init__(config, display_manager, cache_manager, logger, sport_key)


    def _draw_scorebug_layout(self, game: Dict, force_clear: bool = False) -> None:
        """Draw the detailed scorebug layout for a live Basketball game."""
        try:
            
            # Use display_manager.matrix dimensions directly
            display_width = self.display_manager.matrix.width if hasattr(self.display_manager, 'matrix') and self.display_manager.matrix else self.display_width
            display_height = self.display_manager.matrix.height if hasattr(self.display_manager, 'matrix') and self.display_manager.matrix else self.display_height
            
            main_img = Image.new('RGBA', (display_width, display_height), (0, 0, 0, 255))
            overlay = Image.new('RGBA', (display_width, display_height), (0, 0, 0, 0))
            draw_overlay = ImageDraw.Draw(overlay)

            home_logo = self._load_and_resize_logo(game["home_id"], game["home_abbr"], game["home_logo_path"], game.get("home_logo_url"))
            away_logo = self._load_and_resize_logo(game["away_id"], game["away_abbr"], game["away_logo_path"], game.get("away_logo_url"))

            if not home_logo or not away_logo:
                self.logger.error(f"Failed to load logos for live game: {game.get('id')}")
                # Draw on the copy that is pasted. Drawing on one throwaway
                # convert() and pasting another left a black panel.
                error_img = main_img.convert('RGB')
                draw_final = ImageDraw.Draw(error_img)
                self._draw_text_with_outline(draw_final, "Logo Error", (5, 5), self.fonts['status'])
                self.display_manager.image.paste(error_img, (0, 0))
                self.display_manager.update_display()
                return

            center_y = display_height // 2

            # Draw logos
            home_x = display_width - home_logo.width + 10 + self._get_layout_offset('home_logo', 'x_offset')
            home_y = center_y - (home_logo.height // 2) + self._get_layout_offset('home_logo', 'y_offset')
            main_img.paste(home_logo, (home_x, home_y), home_logo)

            away_x = -10 + self._get_layout_offset('away_logo', 'x_offset')
            away_y = center_y - (away_logo.height // 2) + self._get_layout_offset('away_logo', 'y_offset')
            main_img.paste(away_logo, (away_x, away_y), away_logo)

            # Period/Quarter and Clock (Top center)
            period_clock_text = f"{game.get('period_text', '')} {game.get('clock', '')}".strip()
            if game.get("is_halftime"):
                period_clock_text = "Halftime"
            elif game.get("is_period_break"):
                period_clock_text = game.get("status_text", "Period Break")

            # Prepend tournament round for March Madness games
            if self.show_round and game.get("is_tournament") and game.get("tournament_round"):
                round_text = game["tournament_round"]
                candidate = f"{round_text} {period_clock_text}"
                candidate_width = draw_overlay.textlength(candidate, font=self.fonts['time'])
                if candidate_width <= display_width - 40:
                    period_clock_text = candidate

            status_width = draw_overlay.textlength(period_clock_text, font=self.fonts['time'])
            status_x = (display_width - status_width) // 2 + self._get_layout_offset('status', 'x_offset')
            status_y = 1 + self._get_layout_offset('status', 'y_offset')
            self._draw_text_with_outline(draw_overlay, period_clock_text, (status_x, status_y), self.fonts['time'])
            top_span = (status_x, status_x + status_width)

            # Scores (centered) - convert to integers to remove decimal points
            def format_score(score):
                """Format score as integer string, removing decimals."""
                try:
                    # Handle None or empty values
                    if score is None:
                        return "0"
                    
                    # If it's already a string, try to parse it
                    if isinstance(score, str):
                        # Remove any whitespace
                        score = score.strip()
                        # If empty, return 0
                        if not score:
                            return "0"
                        
                        # Check if it's a JSON string (starts with { or [)
                        if score.startswith(('{', '[')):
                            try:
                                import json
                                # Try to parse as JSON
                                parsed = json.loads(score)
                                if isinstance(parsed, dict):
                                    score_value = parsed.get("value", parsed.get("displayValue", parsed.get("score", 0)))
                                elif isinstance(parsed, list) and len(parsed) > 0:
                                    score_value = parsed[0]
                                else:
                                    score_value = parsed
                                return str(int(float(score_value)))
                            except (json.JSONDecodeError, ValueError):
                                # If JSON parsing fails, try to extract number from string
                                numbers = re.findall(r'\d+', score)
                                if numbers:
                                    return str(int(numbers[0]))
                                self.logger.warning(f"Could not parse JSON score string: {score}")
                                return "0"
                        
                        # Try to extract number from string (handles cases where score might be a string representation of something else)
                        try:
                            return str(int(float(score)))
                        except ValueError:
                            # Try to extract first number from string
                            numbers = re.findall(r'\d+', score)
                            if numbers:
                                return str(int(numbers[0]))
                            self.logger.warning(f"Could not parse score string: {score}")
                            return "0"
                    
                    # Handle dict (shouldn't happen if extraction worked, but be safe)
                    if isinstance(score, dict):
                        score_value = score.get("value", score.get("displayValue", 0))
                        return str(int(float(score_value)))
                    
                    # Handle numeric types
                    return str(int(float(score)))
                except (ValueError, TypeError) as e:
                    self.logger.warning(f"Error formatting score: {e}, score type: {type(score)}, score value: {score}")
                    return "0"
            
            home_score = format_score(game.get("home_score", "0"))
            away_score = format_score(game.get("away_score", "0"))
            score_text = f"{away_score}-{home_score}"
            score_width = draw_overlay.textlength(score_text, font=self.fonts['score'])
            score_x = (display_width - score_width) // 2 + self._get_layout_offset('score', 'x_offset')
            score_y = (display_height // 2) - 3 + self._get_layout_offset('score', 'y_offset')
            self._draw_text_with_outline(draw_overlay, score_text, (score_x, score_y), self.fonts['score'])

            # Draw odds if available
            if 'odds' in game and game['odds']:
                self._draw_dynamic_odds(draw_overlay, game['odds'], display_width, display_height,
                                        top_span=top_span)

            # Draw records, rankings, or tournament seeds if enabled
            is_tourney = game.get("is_tournament", False)
            show_seeds = is_tourney and self.show_seeds

            if self.show_records or self.show_ranking or show_seeds:
                record_font = self.fonts.get("record") or self.fonts.get("status") or ImageFont.load_default()

                # Get team abbreviations
                away_abbr = game.get('away_abbr', '')
                home_abbr = game.get('home_abbr', '')

                record_bbox = draw_overlay.textbbox((0, 0), "0-0", font=record_font)
                record_height = record_bbox[3] - record_bbox[1]
                record_y = display_height - record_height - 1 + self._get_layout_offset('record', 'y_offset')
                self.logger.debug(f"Record positioning: height={record_height}, record_y={record_y}, display_height={display_height}")

                # Display away team info
                if away_abbr:
                    # Tournament seeds take priority over AP rankings
                    if show_seeds and game.get("away_seed", 0) > 0:
                        away_text = f"({game['away_seed']})"
                    elif self.show_ranking and self.show_records:
                        away_rank = self._team_rankings_cache.get(away_abbr, 0)
                        if away_rank > 0:
                            away_text = f"#{away_rank}"
                        else:
                            away_text = game.get('away_record', '')
                    elif self.show_ranking:
                        away_rank = self._team_rankings_cache.get(away_abbr, 0)
                        if away_rank > 0:
                            away_text = f"#{away_rank}"
                        else:
                            away_text = ''
                    elif self.show_records:
                        away_text = game.get('away_record', '')
                    else:
                        away_text = ''

                    if away_text:
                        away_record_x = 3 + self._get_layout_offset('record', 'away_x_offset')
                        self.logger.debug(f"Drawing away ranking '{away_text}' at ({away_record_x}, {record_y})")
                        self._draw_text_with_outline(
                            draw_overlay, away_text,
                            (away_record_x + self._ranking_offset(away_text, 'x_offset'),
                             record_y + self._ranking_offset(away_text, 'y_offset')),
                            record_font)

                # Display home team info
                if home_abbr:
                    # Tournament seeds take priority over AP rankings
                    if show_seeds and game.get("home_seed", 0) > 0:
                        home_text = f"({game['home_seed']})"
                    elif self.show_ranking and self.show_records:
                        home_rank = self._team_rankings_cache.get(home_abbr, 0)
                        if home_rank > 0:
                            home_text = f"#{home_rank}"
                        else:
                            home_text = game.get('home_record', '')
                    elif self.show_ranking:
                        home_rank = self._team_rankings_cache.get(home_abbr, 0)
                        if home_rank > 0:
                            home_text = f"#{home_rank}"
                        else:
                            home_text = ''
                    elif self.show_records:
                        home_text = game.get('home_record', '')
                    else:
                        home_text = ''

                    if home_text:
                        home_record_bbox = draw_overlay.textbbox((0, 0), home_text, font=record_font)
                        home_record_width = home_record_bbox[2] - home_record_bbox[0]
                        home_record_x = display_width - home_record_width - 3 + self._get_layout_offset('record', 'home_x_offset')
                        self.logger.debug(f"Drawing home ranking '{home_text}' at ({home_record_x}, {record_y})")
                        self._draw_text_with_outline(
                            draw_overlay, home_text,
                            (home_record_x + self._ranking_offset(home_text, 'x_offset'),
                             record_y + self._ranking_offset(home_text, 'y_offset')),
                            record_font)

            # Composite the text overlay onto the main image
            main_img = Image.alpha_composite(main_img, overlay)
            main_img = main_img.convert('RGB')

            # Display the final image
            self.display_manager.image = main_img
            self.display_manager.update_display()

        except Exception as e:
            self.logger.error(f"Error displaying live Basketball game: {e}", exc_info=True)
