"""Club and national-team names that soccer favorite/exclude lists accept.

ESPN identifies a team by its abbreviation (`LIV`, `RMA`), and every match
compares `home_abbr in favorite_teams`, so a list entry written as
"Liverpool" or "liv" never matched. `normalize_team_list` maps each entry to
the abbreviation before the managers see it: a known name (accents and case
ignored) becomes its code, anything else is upper-cased.

NAME_TO_ABBR is generated from TEAMS.md (same names, same codes). Regenerate
it when TEAMS.md changes; test_team_names_match.py checks the two agree.
"""

from __future__ import annotations

import unicodedata
from typing import Iterable, List

NAME_TO_ABBR = {
    # Premier League (eng.1)
    'afc bournemouth': 'BOU',
    'arsenal': 'ARS',
    'aston villa': 'AVL',
    'brentford': 'BRE',
    'brighton & hove albion': 'BHA',
    'chelsea': 'CHE',
    'coventry city': 'COV',
    'crystal palace': 'CRY',
    'everton': 'EVE',
    'fulham': 'FUL',
    'hull city': 'HUL',
    'ipswich town': 'IPS',
    'leeds united': 'LEE',
    'liverpool': 'LIV',
    'manchester city': 'MNC',
    'manchester united': 'MAN',
    'newcastle united': 'NEW',
    'nottingham forest': 'NFO',
    'sunderland': 'SUN',
    'tottenham hotspur': 'TOT',
    # La Liga (esp.1)
    'alaves': 'ALA',
    'athletic club': 'ATH',
    'atletico madrid': 'ATM',
    'barcelona': 'BAR',
    'celta vigo': 'CEL',
    'deportivo la coruna': 'DEP',
    'elche': 'ELC',
    'espanyol': 'ESP',
    'getafe': 'GET',
    'levante': 'LEV',
    'malaga': 'MCF',
    'osasuna': 'OSA',
    'racing santander': 'RAC',
    'rayo vallecano': 'RAY',
    'real betis': 'BET',
    'real madrid': 'RMA',
    'real sociedad': 'RSO',
    'sevilla': 'SEV',
    'valencia': 'VAL',
    'villarreal': 'VIL',
    # Bundesliga (ger.1)
    '1. fc union berlin': 'FCU',
    'bayer leverkusen': 'B04',
    'bayern munich': 'MUN',
    'borussia dortmund': 'DOR',
    'borussia monchengladbach': 'BMG',
    'eintracht frankfurt': 'SGE',
    'fc augsburg': 'FCA',
    'fc cologne': 'KOE',
    'hamburg sv': 'HSV',
    'mainz': 'M05',
    'rb leipzig': 'RBL',
    'sc freiburg': 'SCF',
    'sc paderborn 07': 'SCP',
    'schalke 04': 'S04',
    'sv elversberg': 'ELV',
    'tsg hoffenheim': 'TSG',
    'vfb stuttgart': 'VFB',
    'werder bremen': 'SVW',
    # Serie A (ita.1)
    'ac milan': 'MIL',
    'as roma': 'ROMA',
    'atalanta': 'ATA',
    'bologna': 'BOL',
    'cagliari': 'CAG',
    'como': 'COMO',
    'fiorentina': 'FIO',
    'frosinone': 'FRO',
    'genoa': 'GEN',
    'internazionale': 'INT',
    'juventus': 'JUV',
    'lazio': 'LAZ',
    'lecce': 'LEC',
    'monza': 'MON',
    'napoli': 'NAP',
    'parma': 'PAR',
    'sassuolo': 'SAS',
    'torino': 'TOR',
    'udinese': 'UDI',
    'venezia': 'VEN',
    # Ligue 1 (fra.1)
    'aj auxerre': 'AUX',
    'angers': 'ANG',
    'as monaco': 'MON',
    'brest': 'BRE',
    'le havre ac': 'HAC',
    'le mans': 'MNS',
    'lens': 'RCL',
    'lille': 'LILL',
    'lorient': 'LOR',
    'lyon': 'LYON',
    'marseille': 'OLM',
    'nice': 'NICE',
    'paris fc': 'PAR',
    'paris saint-germain': 'PSG',
    'stade rennais': 'REN',
    'strasbourg': 'STR',
    'toulouse': 'TOU',
    'troyes': 'TRY',
    # MLS (usa.1)
    'atlanta united fc': 'ATL',
    'austin fc': 'ATX',
    'cf montreal': 'MTL',
    'charlotte fc': 'CLT',
    'chicago fire fc': 'CHI',
    'colorado rapids': 'COL',
    'columbus crew': 'CLB',
    'd.c. united': 'DC',
    'fc cincinnati': 'CIN',
    'fc dallas': 'DAL',
    'houston dynamo fc': 'HOU',
    'inter miami cf': 'MIA',
    'la galaxy': 'LA',
    'lafc': 'LAFC',
    'minnesota united fc': 'MIN',
    'nashville sc': 'NSH',
    'new england revolution': 'NE',
    'new york city fc': 'NYC',
    'orlando city sc': 'ORL',
    'philadelphia union': 'PHI',
    'portland timbers': 'POR',
    'real salt lake': 'RSL',
    'red bull new york': 'RBNY',
    'san diego fc': 'SD',
    'san jose earthquakes': 'SJ',
    'seattle sounders fc': 'SEA',
    'sporting kansas city': 'SKC',
    'st. louis city sc': 'STL',
    'toronto fc': 'TOR',
    'vancouver whitecaps': 'VAN',
    # Liga Portugal (por.1)
    'academico de viseu': 'AVF',
    'alverca': 'ALV',
    'arouca': 'FCA',
    'benfica': 'SLB',
    'braga': 'SCB',
    'c.d. nacional': 'CDN',
    'casa pia': 'CPAC',
    'estoril': 'EPF',
    'estrela': 'EST',
    'fc famalicao': 'FCF',
    'fc porto': 'FCP',
    'gil vicente': 'GVFC',
    'maritimo': 'MAR',
    'moreirense': 'MFC',
    'rio ave': 'RAFC',
    'santa clara': 'CDSC',
    'sporting cp': 'SCP',
    'vitoria de guimaraes': 'VSC',
    # FIFA World Cup 2026 (fifa.world)
    'algeria': 'ALG',
    'argentina': 'ARG',
    'australia': 'AUS',
    'austria': 'AUT',
    'belgium': 'BEL',
    'bosnia-herzegovina': 'BIH',
    'brazil': 'BRA',
    'canada': 'CAN',
    'cape verde': 'CPV',
    'colombia': 'COL',
    'congo dr': 'COD',
    'croatia': 'CRO',
    'curacao': 'CUW',
    'czechia': 'CZE',
    'ecuador': 'ECU',
    'egypt': 'EGY',
    'england': 'ENG',
    'france': 'FRA',
    'germany': 'GER',
    'ghana': 'GHA',
    'haiti': 'HAI',
    'iran': 'IRN',
    'iraq': 'IRQ',
    'ivory coast': 'CIV',
    'japan': 'JPN',
    'jordan': 'JOR',
    'mexico': 'MEX',
    'morocco': 'MAR',
    'netherlands': 'NED',
    'new zealand': 'NZL',
    'norway': 'NOR',
    'panama': 'PAN',
    'paraguay': 'PAR',
    'portugal': 'POR',
    'qatar': 'QAT',
    'saudi arabia': 'KSA',
    'scotland': 'SCO',
    'senegal': 'SEN',
    'south africa': 'RSA',
    'south korea': 'KOR',
    'spain': 'ESP',
    'sweden': 'SWE',
    'switzerland': 'SUI',
    'tunisia': 'TUN',
    'turkiye': 'TUR',
    'united states': 'USA',
    'uruguay': 'URU',
    'uzbekistan': 'UZB',
}


def _key(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold().strip()


def normalize_team(entry) -> str:
    """One list entry as the abbreviation ESPN uses for that team."""
    if not isinstance(entry, str):
        return entry
    text = entry.strip()
    return NAME_TO_ABBR.get(_key(text), text.upper())


def normalize_team_list(entries: Iterable) -> List:
    """Map a favorite/exclude list to abbreviations, keeping order, dropping repeats."""
    result: List = []
    for entry in entries or []:
        code = normalize_team(entry)
        if code and code not in result:
            result.append(code)
    return result
