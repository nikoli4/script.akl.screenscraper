# -*- coding: utf-8 -*-
#
# Advanced Kodi Launcher scraping engine for Screenscraper.

# Copyright (c) 2020-2021 Chrisism
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; version 2 of the License.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See the GNU General Public License for more details.

# --- Python standard library ---
from __future__ import unicode_literals
from __future__ import division

import logging
import json
import re
import base64
import zipfile
import time
from datetime import datetime, timedelta

from urllib.parse import quote_plus, quote

# --- AKL packages ---
from akl import constants, platforms, settings
from akl.utils import io, net, kodi, text
from akl.scrapers import Scraper
from akl.api import ROMObj, MetaDataObj
from resources.lib.title_matching import (
    match_title, get_fallback_queries,
    get_parent_title, classify_parent_title,
    choose_safe_search_title
)

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------------------------------------
# ScreenScraper online scraper. Uses V2 API.
#
# | Site        | https://www.screenscraper.fr             |
# | API V1 docs | https://www.screenscraper.fr/webapi.php  |
# | API V2 docs | https://www.screenscraper.fr/webapi2.php |
#
# In the API documentation page some API function can be called as a test. Other test functions
# fail when called (invalid data, no user name/pass, etc.).
#
# * If no games are found with jeuInfos.php an HTTP status code 404 is returned.
# * If no platform (platform id = 0) is used ScreenScraper returns garbage, a totally unrelated
#   game to the one being searched. It is not advisable to use this scraper with a wrong
#   platform.
#
# ssuserInfos.php : Informations sur l'utilisateur ScreenScraper
# userlevelsListe.php : Liste des niveaux utilisateurs de ScreenScraper
# nbJoueursListe.php : Liste des nombres de joueurs
# supportTypesListe.php : Liste des types de supports
# romTypesListe.php : Liste des types de roms
# genresListe.php : Liste des genres
# regionsListe.php : Liste des regions
# languesListe.php : Liste des langues
# classificationListe.php : Liste des Classification (Game Rating)
#
# mediaGroup.php : T├⌐l├⌐chargement des m├⌐dias images des groupes de jeux
# mediaCompagnie.php : T├⌐l├⌐chargement des m├⌐dias images des groupes de jeux
#
# systemesListe.php : Liste des syst├¿mes / informations syst├¿mes / informations m├⌐dias syst├¿mes
# mediaSysteme.php : T├⌐l├⌐chargement des m├⌐dias images des syst├¿mes
# mediaVideoSysteme.php : T├⌐l├⌐chargement des m├⌐dias vid├⌐os des syst├¿mes
#
# jeuRecherche.php : Recherche d'un jeu avec son nom (retourne une table de jeux (limit├⌐ a 30 jeux)
#                    class├⌐s par probabilit├⌐)
# jeuInfos.php : Informations sur un jeu / M├⌐dias d'un jeu
# mediaJeu.php : T├⌐l├⌐chargement des m├⌐dias images des jeux
# mediaVideoJeu.php : T├⌐l├⌐chargement des m├⌐dias vid├⌐os des jeux
# mediaManuelJeu.php : T├⌐l├⌐chargement des manuels des jeux
#
# botNote.php : Syst├¿me pour l'automatisation d'envoi de note de jeu d'un membre ScreenScraper
# botProposition.php : Syst├¿me pour automatisation d'envoi de propositions d'infos ou de m├⌐dias
#                      a ScreenScraper
#
# >>> Liste des types d'infos textuelles pour les jeux (modiftypeinfo) <<<
# >>> Liste des types d'infos textuelles pour les roms (modiftypeinfo) <<<
#
# >>> Liste des types de m├⌐dia (regionsListe) <<<
# sstitle  Screenshot  Titre  png  obligatoire
# ss       Screenshot         png  obligatoire
# fanart   Fan Art            jpg
# ...
#
# --- API call examples ---
# * All API calls have parameters devid, devpassword, softname, output, ssid, sspassword
#   so I do not include them in the examples.
#
# * API call to get all game information. This API call return one game or fails.
#
#   https://www.screenscraper.fr/api/jeuInfos.php?
#   &crc=50ABC90A
#   &systemeid=1
#   &romtype=rom
#   &romnom=Sonic%20The%20Hedgehog%202%20(World).zip
#   &romtaille=749652
#   &gameid=1234 (Forces game, ROM info not necessary in this case).
#
# * API call to search for games:
#
#   https://www.screenscraper.fr/api/jeuRecherche.php?
#   &systemeid  (Optional)
#   &recherche  (Mandatory)
#
# ------------------------------------------------------------------------------------------------
class ScreenScraper(Scraper):
    # --- Class variables ------------------------------------------------------------------------
    supported_metadata_list = [
        constants.META_TITLE_ID,
        constants.META_YEAR_ID,
        constants.META_GENRE_ID,
        constants.META_DEVELOPER_ID,
        constants.META_NPLAYERS_ID,
        constants.META_ESRB_ID,
        constants.META_PLOT_ID,
    ]
    supported_asset_list = [
        constants.ASSET_FANART_ID,
        constants.ASSET_BANNER_ID,
        constants.ASSET_CLEARLOGO_ID,
        constants.ASSET_TITLE_ID,
        constants.ASSET_SNAP_ID,
        constants.ASSET_BOXFRONT_ID,
        constants.ASSET_BOXBACK_ID,
        constants.ASSET_3DBOX_ID,
        constants.ASSET_CARTRIDGE_ID,
        constants.ASSET_MAP_ID,
        # ASSET_MANUAL_ID,
        constants.ASSET_TRAILER_ID,
    ]

    supported_system_asset_list = [
        constants.ASSET_ICON_ID,
        constants.ASSET_FANART_ID,
        constants.ASSET_BANNER_ID,
        constants.ASSET_CLEARLOGO_ID,
        constants.ASSET_POSTER_ID,
        constants.ASSET_CONTROLLER_ID,
        constants.ASSET_TRAILER_ID,
        constants.ASSET_CONSOLE_ID,
    ]

    # Unsupported AKL types:
    # manuel (Manual)
    # screenmarquee (Marquee with lower aspec ratio, more squared than rectangular).
    # box-2D-side (Box spine)
    # box-texture (Box front, spine and back combined).
    # support-texture (Cartridge/CD scan texture)
    # bezel-16-9 (Bezel for 16:9 horizontal monitors)
    # mixrbv1 (Mix recalbox Version 1)
    # mixrbv2 (Mix recalbox Version 2)
    asset_name_mapping = {
        'fanart'             : constants.ASSET_FANART_ID,
        'screenmarqueesmall' : constants.ASSET_BANNER_ID,
        'steamgrid'          : constants.ASSET_BANNER_ID,
        'wheel'              : constants.ASSET_CLEARLOGO_ID,
        'wheel-carbon'       : constants.ASSET_CLEARLOGO_ID,
        'wheel-steel'        : constants.ASSET_CLEARLOGO_ID,
        'sstitle'            : constants.ASSET_TITLE_ID,
        'ss'                 : constants.ASSET_SNAP_ID,
        'box-2D'             : constants.ASSET_BOXFRONT_ID,
        'box-2D-back'        : constants.ASSET_BOXBACK_ID,
        'box-3D'             : constants.ASSET_3DBOX_ID,
        'support-2D'         : constants.ASSET_CARTRIDGE_ID,
        'maps'               : constants.ASSET_MAP_ID,
        'video'              : constants.ASSET_TRAILER_ID,
    }

    # List of country/region suffixes supported by ScreenScraper.
    # Get list with API regionsListe.php call.
    # Items at the beginning will be searched first.
    # This code is automatically generated by script scrap_ScreenScraper_list_regions.py
    region_list = [
        'wor', # World
        'eu',  # Europe
        'us',  # USA
        'jp',  # Japan
        'ss',  # ScreenScraper
        'ame', # American continent
        'asi', # Asia
        'au',  # Australia
        'bg',  # Bulgaria
        'br',  # Brazil
        'ca',  # Canada
        'cl',  # Chile
        'cn',  # China
        'cus', # Custom
        'cz',  # Czech republic
        'de',  # Germany
        'dk',  # Denmark
        'fi',  # Finland
        'fr',  # France
        'gr',  # Greece
        'hu',  # Hungary
        'il',  # Israkl
        'it',  # Italy
        'kr',  # Korea
        'kw',  # Kuwait
        'mor', # Middle East
        'nl',  # Netherlands
        'no',  # Norway
        'nz',  # New Zealand
        'oce', # Oceania
        'pe',  # Peru
        'pl',  # Poland
        'pt',  # Portugal
        'ru',  # Russia
        'se',  # Sweden
        'sk',  # Slovakia
        'sp',  # Spain
        'tr',  # Turkey
        'tw',  # Taiwan
        'uk',  # United Kingdom
    ]

    # This code is automatically generated by script scrap_ScreenScraper_list_languages.py
    language_list = [
        'en',  # English
        'es',  # Spanish
        'ja',  # Japanese
        'cz',  # Czech
        'da',  # Danish
        'de',  # German
        'fi',  # Finnish
        'fr',  # French
        'hu',  # Hungarian
        'it',  # Italian
        'ko',  # Korean
        'nl',  # Dutch
        'no',  # Norwegian
        'pl',  # Polish
        'pt',  # Portuguese
        'ru',  # Russian
        'sk',  # Slovak
        'sv',  # Swedish
        'tr',  # Turkish
        'zh',  # Chinese
    ]

    # This allows to change the API version easily.
    URL_jeuInfos            = 'https://www.screenscraper.fr/api2/jeuInfos.php'
    URL_jeuRecherche        = 'https://www.screenscraper.fr/api2/jeuRecherche.php'
    URL_image               = 'https://www.screenscraper.fr/image.php'
    URL_mediaJeu            = 'https://www.screenscraper.fr/api2/mediaJeu.php'

    URL_ssuserInfos         = 'https://www.screenscraper.fr/api2/ssuserInfos.php'
    URL_userlevelsListe     = 'https://www.screenscraper.fr/api2/userlevelsListe.php'
    URL_supportTypesListe   = 'https://www.screenscraper.fr/api2/supportTypesListe.php'
    URL_romTypesListe       = 'https://www.screenscraper.fr/api2/romTypesListe.php'
    URL_genresListe         = 'https://www.screenscraper.fr/api2/genresListe.php'
    URL_regionsListe        = 'https://www.screenscraper.fr/api2/regionsListe.php'
    URL_languesListe        = 'https://www.screenscraper.fr/api2/languesListe.php'
    URL_classificationListe = 'https://www.screenscraper.fr/api2/classificationListe.php'
    URL_systemesListe       = 'https://www.screenscraper.fr/api2/systemesListe.php'

    # Time to wait in get_assets() in seconds (float) to avoid scraper overloading.
    TIME_WAIT_GET_ASSETS = 1.2

    # --- Constructor ----------------------------------------------------------------------------
    def __init__(self):
        # --- This scraper settings ---
        self.dev_id       = 'V2ludGVybXV0ZTAxMTA='
        self.dev_pass     = 'VDlwU3J6akZCbWZRbWM4Yg=='
        self.softname     = settings.getSetting('scraper_screenscraper_AKL_softname')
        self.ssid         = settings.getSetting('scraper_screenscraper_ssid')
        self.sspassword   = settings.getSetting('scraper_screenscraper_sspass')
        self.region_idx   = settings.getSettingAsInt('scraper_screenscraper_region')
        self.language_idx = settings.getSettingAsInt('scraper_screenscraper_language')

        # --- Internal stuff ---
        self.last_get_assets_call = datetime.now()

        # Create list of regions to search stuff. Put the user preference first.
        self.user_region = ScreenScraper.region_list[self.region_idx]
        logger.debug('ScreenScraper.__init__() User preferred region "{}"'.format(self.user_region))

        # Create list of languages to search stuff. Put the user preference first.
        self.user_language = ScreenScraper.language_list[self.language_idx]
        logger.debug('ScreenScraper.__init__() User preferred language "{}"'.format(self.user_language))

        cache_dir = settings.getSettingAsFilePath('scraper_cache_dir')
        super(ScreenScraper, self).__init__(cache_dir)

    # --- Base class abstract methods ------------------------------------------------------------
    def get_name(self): return 'ScreenScraper'

    def get_filename(self): return 'ScreenScraper'

    def supports_disk_cache(self): return True

    def supports_search_string(self): return False

    def supports_metadata_ID(self, metadata_ID):
        return True if metadata_ID in ScreenScraper.supported_metadata_list else False

    def supports_metadata(self): return True

    def supports_asset_ID(self, asset_ID):
        return True if asset_ID in ScreenScraper.supported_asset_list else False

    def supports_assets(self): return True

    # ScreenScraper user login/password is mandatory. Actually, SS seems to work if no user
    # login/password is given, however it seems that the number of API requests is very
    # limited.
    def check_before_scraping(self, status_dic):
        if self.ssid and self.sspassword:
            logger.debug('ScreenScraper.check_before_scraping() ScreenScraper user name and pass OK.')
            return
        logger.error('ScreenScraper.check_before_scraping() ScreenScraper user name and/or pass not configured.')
        logger.error('ScreenScraper.check_before_scraping() Disabling ScreenScraper scraper.')
        self.scraper_deactivated = True
        status_dic['status'] = False
        status_dic['dialog'] = kodi.KODI_MESSAGE_DIALOG
        status_dic['msg'] = (
            'AKL requires your ScreenScraper user name and password. '
            'Create a user account in https://www.screenscraper.fr/ '
            'and set you user name and password in AKL addon settings.'
        )

    # _search_candidates_jeuInfos() uses the internal cache.
    # ScreenScraper uses the candidates and internal cache. It does not use the
    # medatada and asset caches at all because the metadata and assets are generated
    # with the internal cache.
    # Search term is always None for this scraper. Rom file and ROM checksums are used
    # to search ROMs.
    def prepare_cached_candidate(self, candidate, rom):
        """Restore shortcut titles without changing cached dictionaries."""
        if not isinstance(candidate, dict) or not candidate:
            return candidate

        rom_file = rom.get_scanned_data_element_as_file('file')
        shortcut_title = None
        if rom_file is not None:
            filename = rom_file.getBase()
            if isinstance(filename, str) and filename.lower().endswith('.lnk'):
                title = filename[:-4]
                if title.strip():
                    shortcut_title = title

        if shortcut_title is not None:
            if candidate.get('shortcut_original_title') == shortcut_title:
                return candidate
            return dict(candidate, shortcut_original_title=shortcut_title)

        if 'shortcut_original_title' in candidate:
            prepared = dict(candidate)
            prepared.pop('shortcut_original_title')
            return prepared

        return candidate

    def get_candidates(self, search_term:str, rom:ROMObj, platform, status_dic):
        # If the scraper is disabled return None and do not mark error in status_dic.
        # Candidate will not be introduced in the disk cache and will be scraped again.
        if self.scraper_disabled:
            logger.debug('ScreenScraper.get_candidates() Scraper disabled. Returning empty data.')
            return None

        # Prepare data for scraping.
        rom_FN = rom.get_scanned_data_element_as_file('file')

        if rom_FN is None:
            # Virtual games (for example, Steam entries) have no physical ROM.
            # AKL supplies their display title as the search term.
            scraper_platform = convert_AKL_platform_to_ScreenScraper(platform)
            virtual_title = (search_term or rom.get_name() or '').strip()

            if not virtual_title or virtual_title.isnumeric():
                logger.warning(
                    'ScreenScraper.get_candidates() Virtual game has no valid '
                    'search title: "{}"'.format(virtual_title)
                )
                return None

            logger.debug(
                'ScreenScraper.get_candidates() Virtual game detected. '
                'Using title search "{}"'.format(virtual_title)
            )

            return self._search_candidates_jeuRecherche(
                search_term,
                virtual_title,
                platform,
                scraper_platform,
                status_dic,
                virtual_game=True
            )

        rompath = rom_FN.getPath()
        scraper_platform = convert_AKL_platform_to_ScreenScraper(platform)

        # --- Get candidates ---
        # ScreenScraper jeuInfos.php returns absolutely everything about a single ROM, including
        # metadata, artwork, etc. jeuInfos.php returns one game or nothing at all.
        # ScreenScraper returns only one game or nothing at all.
        logger.debug('ScreenScraper.get_candidates() rompath      "{}"'.format(rompath))
        #logger.debug('ScreenScraper.get_candidates() romchecksums "{}"'.format(romchecksums_path))
        logger.debug('ScreenScraper.get_candidates() AKL platform "{}"'.format(platform))
        logger.debug('ScreenScraper.get_candidates() SS platform  "{}"'.format(scraper_platform))
        # Any gaming platform may use Windows .lnk shortcuts as launch targets.
        # Hashing a shortcut cannot identify the game in ScreenScraper.
        # Search by title using the ROM's assigned gaming platform instead.
        # Non-shortcut files retain their existing ROM search behaviour.
        if rom_FN.getBase().lower().endswith('.lnk'):
            if scraper_platform == DEFAULT_PLAT_SCREENSCRAPER:
                logger.warning(
                    'ScreenScraper.get_candidates() '
                    'Shortcut platform is unsupported: "{}"'.format(platform)
                )
                return []
            rombase_noext = rom_FN.getBase()[:-4]
            logger.debug('ScreenScraper.get_candidates() Windows shortcut detected. Using name search "{}"'.format(rombase_noext))
            candidate_list = self._search_windows_shortcut(search_term, rombase_noext, platform, scraper_platform, status_dic)
            # Preserve the shortcut title with each candidate so it survives
            # selection and disk caching without leaking into other games.
            if status_dic['status'] and candidate_list:
                candidate_list = [
                    dict(candidate, shortcut_original_title=rombase_noext)
                    for candidate in candidate_list
                ]
        elif platform == 'Sony PlayStation 3' and self._is_ps3_eboot_path(rompath):
            ps3_title = self._get_ps3_folder_title(rompath)
            logger.debug('ScreenScraper.get_candidates() PS3 EBOOT detected. Using parent game-folder title "{}"'.format(ps3_title))
            candidate_list = self._search_ps3_eboot(ps3_title, platform, scraper_platform, status_dic)
        else:
            candidate_list = self._search_candidates_jeuInfos(
                rom_FN, platform, scraper_platform, status_dic)

            # If the checksum/filename lookup could not identify the ROM, fall back
            # to ScreenScraper's title-search API. The selected candidate's full
            # jeuInfos response will be fetched later by _ensure_selected_game_cached()
            # for metadata and assets.
            if status_dic['status'] and not candidate_list:
                rombase_noext = rom_FN.getBase()
                if '.' in rombase_noext:
                    rombase_noext = rombase_noext.rsplit('.', 1)[0]

                parent_title = get_parent_title(rompath)
                requested_title = choose_safe_search_title(
                    rombase_noext,
                    search_term or rombase_noext,
                    parent_title
                )

                # The parent folder may provide an alternate title when a
                # collection filename contains an internal ordering number.
                # Classification does not authorize automatic matching.
                parent_relationship = classify_parent_title(
                    requested_title, parent_title
                )

                if parent_relationship == 'alternative':
                    logger.debug(
                        'ScreenScraper.get_candidates() '
                        'Ambiguous parent-folder alternative "{}" for "{}"'.format(
                            parent_title, requested_title
                        )
                    )

                logger.debug(
                    'ScreenScraper.get_candidates() jeuInfos found no match. '
                    'Falling back to name search "{}"'.format(requested_title)
                )

                candidate_list = self._search_candidates_jeuRecherche(
                    search_term,
                    requested_title,
                    platform,
                    scraper_platform,
                    status_dic,
                    strict_title_match=True
                )

        if not status_dic['status']:
            return None

        return candidate_list

    # This function may be called many times in the ROM Scanner. All calls to this function
    # must be cached. See comments for this function in the Scraper abstract class.
    def get_metadata(self, status_dic):
        # --- If scraper is disabled return immediately and silently ---
        if self.scraper_disabled:
            logger.debug('ScreenScraper.get_metadata() Scraper disabled. Returning empty data.')
            return self._new_gamedata_dic()

        # --- Retrieve jeu_dic from internal cache ---
        if not self._check_disk_cache(Scraper.CACHE_INTERNAL, self.cache_key):
            if not self._ensure_selected_game_cached(status_dic):
                return self._new_gamedata_dic()
        logger.debug('ScreenScraper.get_metadata() Internal cache hit "{}"'.format(self.cache_key))
        jeu_dic = self._retrieve_from_disk_cache(Scraper.CACHE_INTERNAL, self.cache_key)

        # --- Parse game metadata ---
        gamedata = self._new_gamedata_dic()
        selected_candidate = getattr(self, 'candidate', None)
        shortcut_title = (
            selected_candidate.get('shortcut_original_title')
            if isinstance(selected_candidate, dict)
            else None
        )
        if isinstance(shortcut_title, str) and shortcut_title.strip():
            gamedata['title'] = shortcut_title
            logger.debug('ScreenScraper.get_metadata() Preserving shortcut title "{}"'.format(
                shortcut_title))
        else:
            gamedata['title'] = self._parse_meta_title(jeu_dic)
        gamedata['year']      = self._parse_meta_year(jeu_dic)
        gamedata['genre']     = self._parse_meta_genre(jeu_dic)
        gamedata['developer'] = self._parse_meta_developer(jeu_dic)
        gamedata['nplayers']  = self._parse_meta_nplayers(jeu_dic)
        gamedata['esrb']      = self._parse_meta_esrb(jeu_dic)
        gamedata['plot']      = self._parse_meta_plot(jeu_dic)

        return gamedata

    # This function may be called many times in the ROM Scanner. All calls to this function
    # must be cached. See comments for this function in the Scraper abstract class.
    def get_assets(self, asset_info_id:str, status_dic):
        # --- If scraper is disabled return immediately and silently ---
        if self.scraper_disabled:
            logger.debug('ScreenScraper.get_assets() Scraper disabled. Returning empty data.')
            return []

        logger.debug('ScreenScraper.get_assets() Getting assets {} for candidate ID = {}'.format(
            asset_info_id, self.candidate['id']))

        # --- Retrieve jeu_dic from internal cache ---
        if not self._check_disk_cache(Scraper.CACHE_INTERNAL, self.cache_key):
            if not self._ensure_selected_game_cached(status_dic):
                return []
        logger.debug('ScreenScraper.get_assets() Internal cache hit "{}"'.format(self.cache_key))
        jeu_dic = self._retrieve_from_disk_cache(Scraper.CACHE_INTERNAL, self.cache_key)

        # --- Parse game assets ---
        all_asset_list = self._retrieve_all_assets(jeu_dic, status_dic)
        if not status_dic['status']: return None
        asset_list = [asset_dic for asset_dic in all_asset_list if asset_dic['asset_ID'] == asset_info_id]
        logger.debug('ScreenScraper.get_assets() Total assets {} / Returned assets {}'.format(
            len(all_asset_list), len(asset_list)))

        # Wait some time to avoid scraper overloading.
        # As soon as we return from get_assets() the ROM scanner quickly chooses one
        # asset and start the download. Then, get_assets() is called again with different
        # asset_ID. Make sure we wait some time here so there is some time between asset
        # download to not overload ScreenScraper.
        self._wait_for_asset_request()

        return asset_list

    # Sometimes ScreenScraper URLs have spaces. One example is the map images of Genesis Sonic 1.
    # https://www.screenscraper.fr/gameinfos.php?plateforme=1&gameid=5
    # Make sure to escape the spaces in the returned URL.
    def resolve_asset_URL(self, selected_asset, status_dic):
        # For some reason this code does not work well...
        # url = selected_asset['url']
        # if url.startswith('http://'):    return 'http://' + urllib.quote(url[7:])
        # elif url.startswith('https://'): return 'https://' + urllib.quote(url[8:])
        # else:                            raise ValueError
        url = selected_asset['url']
        url_log = self._clean_URL_for_log(url)

        return url, url_log

    def resolve_asset_URL_extension(self, selected_asset, url, status_dic):
        return selected_asset['SS_format']

    # --- This class own methods -----------------------------------------------------------------
    def debug_get_user_info(self, status_dic):
        logger.debug('ScreenScraper.debug_get_user_info() Geting SS user info...')
        url = ScreenScraper.URL_ssuserInfos + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_user_info.json', json_data)

        return json_data

    def debug_get_user_levels(self, status_dic):
        logger.debug('ScreenScraper.debug_get_user_levels() Geting SS user level list...')
        url = ScreenScraper.URL_userlevelsListe + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_user_level_list.json', json_data)

        return json_data

    # nbJoueursListe.php : Liste des nombres de joueurs
    # This function not coded at the moment.

    def debug_get_support_types(self, status_dic):
        logger.debug('ScreenScraper.debug_get_support_types() Geting SS Support Types list...')
        url = ScreenScraper.URL_supportTypesListe + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_support_types_list.json', json_data)

        return json_data

    def debug_get_ROM_types(self, status_dic):
        logger.debug('ScreenScraper.debug_get_ROM_types() Geting SS ROM types list...')
        url = ScreenScraper.URL_romTypesListe + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_ROM_types_list.json', json_data)

        return json_data

    def debug_get_genres(self, status_dic):
        logger.debug('ScreenScraper.debug_get_genres() Geting SS Genre list...')
        url = ScreenScraper.URL_genresListe + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_genres_list.json', json_data)

        return json_data

    def debug_get_regions(self, status_dic):
        logger.debug('ScreenScraper.debug_get_regions() Geting SS Regions list...')
        url = ScreenScraper.URL_regionsListe + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_regions_list.json', json_data)

        return json_data

    def debug_get_languages(self, status_dic):
        logger.debug('ScreenScraper.debug_get_languages() Geting SS Languages list...')
        url = ScreenScraper.URL_languesListe + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_language_list.json', json_data)

        return json_data

    def debug_get_clasifications(self, status_dic):
        logger.debug('ScreenScraper.debug_get_clasifications() Geting SS Clasifications list...')
        url = ScreenScraper.URL_classificationListe + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_clasifications_list.json', json_data)

        return json_data

    def debug_get_platforms(self, status_dic):
        logger.debug('ScreenScraper.debug_get_platforms() Getting SS platforms...')
        url = ScreenScraper.URL_systemesListe + self._get_common_SS_URL()
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_get_platform_list.json', json_data)

        return json_data

    def get_system(self, platform_long_name, status_dic):
        logger.debug(
            'ScreenScraper.get_system() Platform "{}"'.format(
                platform_long_name
            )
        )

        screenscraper_system_id = (
            convert_AKL_platform_to_ScreenScraper(
                platform_long_name
            )
        )

        if screenscraper_system_id == DEFAULT_PLAT_SCREENSCRAPER:
            logger.error(
                'ScreenScraper.get_system() Unsupported platform "{}".'.format(
                    platform_long_name
                )
            )
            return None

        url = (
            ScreenScraper.URL_systemesListe
            + self._get_common_SS_URL()
        )

        json_data = self._retrieve_URL_as_JSON(
            url,
            status_dic
        )

        if not status_dic['status']:
            return None

        systems = json_data.get(
            'response',
            {}
        ).get(
            'systemes',
            []
        )

        for system_dic in systems:
            if str(system_dic.get('id')) == str(screenscraper_system_id):
                logger.info(
                    'ScreenScraper.get_system() Matched "{}" '
                    'to ScreenScraper system ID {}.'.format(
                        platform_long_name,
                        screenscraper_system_id
                    )
                )

                return system_dic

        logger.error(
            'ScreenScraper.get_system() ScreenScraper system ID {} '
            'was not found for platform "{}".'.format(
                screenscraper_system_id,
                platform_long_name
            )
        )

        return None

    def get_system_assets(self, system_dic):
        system_asset_mapping = {
            'icon': constants.ASSET_ICON_ID,
            'background': constants.ASSET_FANART_ID,
            'screenmarquee': constants.ASSET_BANNER_ID,
            'wheel': constants.ASSET_CLEARLOGO_ID,
            'photo': constants.ASSET_POSTER_ID,
            'controller': constants.ASSET_CONTROLLER_ID,
            'video': constants.ASSET_TRAILER_ID,
            'illustration': constants.ASSET_CONSOLE_ID,
        }

        region_priority = [
            'wor',
            'us',
            'eu'
        ]

        selected_assets = []

        for media_type, asset_id in system_asset_mapping.items():
            candidates = [
                media
                for media in (system_dic.get('medias') or [])
                if media.get('type') == media_type
            ]

            if not candidates:
                logger.debug(
                    'ScreenScraper.get_system_assets() '
                    'No "{}" media found.'.format(
                        media_type
                    )
                )
                continue

            selected_media = None

            # Nonregional media such as icon and video.
            for media in candidates:
                if not media.get('region'):
                    selected_media = media
                    break

            # Regional media: World -> USA -> Europe.
            if selected_media is None:
                for region in region_priority:
                    for media in candidates:
                        if media.get('region') == region:
                            selected_media = media
                            break

                    if selected_media is not None:
                        break

            # Final fallback: use the first available version.
            if selected_media is None:
                selected_media = candidates[0]

            asset_data = self._new_assetdata_dic()
            asset_data['asset_ID'] = asset_id
            asset_data['display_name'] = media_type

            region = selected_media.get('region', '')
            if region:
                asset_data['display_name'] += ' ' + region

            asset_data['url'] = selected_media.get('url', '')
            asset_data['SS_format'] = selected_media.get(
                'format',
                ''
            )

            selected_assets.append(asset_data)

            logger.info(
                'ScreenScraper.get_system_assets() '
                'Selected {} -> {} ({})'.format(
                    media_type,
                    asset_id,
                    region if region else 'no region'
                )
            )

        return selected_assets

    def process_system(
            self,
            platform_long_name,
            system_name,
            asset_paths,
            scraper_settings=None,
            progress_callback=None,
            pending_artwork=None):

        logger.info(
            'ScreenScraper.process_system() Processing system "{}".'.format(
                platform_long_name
            )
        )

        status_dic = kodi.new_status_dic(
            'ScreenScraper system scrape OK'
        )

        self.check_before_scraping(status_dic)

        if not status_dic['status']:
            return None

        system_dic = self.get_system(
            platform_long_name,
            status_dic
        )

        if system_dic is None or not status_dic['status']:
            return None

        if pending_artwork is None:
            pending_artwork = []

        if not isinstance(pending_artwork, list):
            raise ValueError(
                "Invalid pending system artwork inventory."
            )

        if pending_artwork:
            raise ValueError(
                "System artwork inventory must initially be empty."
            )

        system_obj = MetaDataObj({
            'assets': {},
            'pending_artwork': pending_artwork,
        })

        release_year = system_dic.get('datedebut')
        if release_year:
            system_obj.set_releaseyear(
                release_year
            )

        developer = system_dic.get('compagnie')
        if developer:
            system_obj.set_developer(
                developer
            )

        selected_assets = self.get_system_assets(
            system_dic
        )

        if scraper_settings is not None:
            allowed_asset_ids = set(
                scraper_settings.asset_IDs_to_scrape or []
            )

            selected_assets = [
                asset for asset in selected_assets
                if asset.get('asset_ID') in allowed_asset_ids
            ]

        if progress_callback:
            progress_callback(
                0,
                len(selected_assets),
                None
            )

        for asset_index, selected_asset in enumerate(
                selected_assets,
                start=1):

            asset_id = selected_asset.get(
                'asset_ID'
            )

            if progress_callback:
                progress_callback(
                    asset_index,
                    len(selected_assets),
                    asset_id
                )

            asset_dir_FN = asset_paths.get(
                asset_id
            )

            if asset_dir_FN is None:
                logger.warning(
                    'ScreenScraper.process_system() '
                    'No destination configured for {}.'.format(
                        asset_id
                    )
                )
                continue

            downloaded_asset = self.download_system_asset(
                selected_asset,
                system_name,
                asset_dir_FN,
                status_dic,
                pending_artwork=pending_artwork,
                overwrite_existing=(
                    scraper_settings.overwrite_existing_assets
                    if scraper_settings is not None else False
                )
            )

            if downloaded_asset is None:
                continue

            asset_path = downloaded_asset.getPath()

            system_obj.set_asset(
                asset_id,
                asset_path
            )

        logger.info(
            'ScreenScraper.process_system() Finished system "{}" '
            'with {} downloaded assets.'.format(
                platform_long_name,
                len(system_obj.get_data_dic()['assets'])
            )
        )

        return system_obj

    def download_system_asset(
            self,
            selected_asset,
            system_name,
            asset_dir_FN,
            status_dic,
            overwrite_existing=False,
            pending_artwork=None):

        if selected_asset is None or asset_dir_FN is None:
            return None

        asset_id = selected_asset.get('asset_ID')

        logger.info(
            'ScreenScraper.download_system_asset() '
            'Downloading {} for "{}".'.format(
                asset_id,
                system_name
            )
        )

        asset_path_noext_FN = (
            asset_dir_FN
            + text.str_to_filename_str(system_name)
        )

        image_url, image_url_log = self.resolve_asset_URL(
            selected_asset,
            status_dic
        )

        if not status_dic['status']:
            return None

        if image_url is None or not image_url:
            logger.error(
                'ScreenScraper.download_system_asset() '
                'Could not resolve URL for {}.'.format(
                    asset_id
                )
            )
            return None

        image_ext = self.resolve_asset_URL_extension(
            selected_asset,
            image_url,
            status_dic
        )

        if not status_dic['status']:
            return None

        if image_ext is None or not image_ext:
            logger.error(
                'ScreenScraper.download_system_asset() '
                'Could not resolve extension for {}.'.format(
                    asset_id
                )
            )
            return None

        if image_ext == 'url':
            return io.Url(image_url)

        image_local_path = asset_path_noext_FN.append(
            '.' + image_ext
        )

        logger.debug(
            'ScreenScraper.download_system_asset() '
            'Downloading {} asset.'.format(asset_id)
        )

        try:
            from pathlib import Path
            from akl.bulk_artwork import (
                stage_bulk_artwork,
                bulk_asset_extension_supported,
            )

            if not isinstance(pending_artwork, list):
                raise ValueError(
                    "Missing pending system artwork inventory."
                )

            destination = Path(
                image_local_path.getPathTranslated()
            )

            if not bulk_asset_extension_supported(
                asset_id,
                destination.suffix.lower()
            ):
                raise ValueError(
                    "Unsupported system artwork extension."
                )

            if destination.is_symlink():
                raise ValueError(
                    "Unsafe system artwork destination."
                )

            if destination.exists() and not overwrite_existing:
                logger.info(
                    'SYSTEM_SCRAPE: Existing artwork protected '
                    'for asset "%s".',
                    asset_id
                )
                return None

            temporary_path = None

            try:
                temporary_path = stage_bulk_artwork(
                    image_url,
                    str(destination)
                )

                pending_artwork.append({
                    'asset_id': asset_id,
                    'final_path': str(destination),
                    'temporary_path': temporary_path,
                })

                temporary_path = None

                logger.info(
                    'SYSTEM_SCRAPE: Staged artwork for asset "%s".',
                    asset_id
                )

            finally:
                if temporary_path is not None:
                    Path(temporary_path).unlink(
                        missing_ok=True
                    )
        except Exception:
            logger.exception(
                'ScreenScraper.download_system_asset() '
                'Failed downloading {}.'.format(
                    asset_id
                )
            )
            return None

        logger.info(
            'ScreenScraper.download_system_asset() '
            'Downloaded {} to "{}".'.format(
                asset_id,
                image_local_path.getPath()
            )
        )

        return image_local_path

    # Debug test function for jeuRecherche.php (game search).
    def debug_game_search(self, search_term, rombase_noext, platform, status_dic):
        logger.debug('ScreenScraper.debug_game_search() Calling jeuRecherche.php...')
        scraper_platform = convert_AKL_platform_to_ScreenScraper(platform)
        system_id = scraper_platform
        recherche = quote(rombase_noext)
        logger.debug('ScreenScraper.debug_game_search() system_id  "{}"'.format(system_id))
        logger.debug('ScreenScraper.debug_game_search() recherche  "{}"'.format(recherche))

        url_tail = '&systemeid={}&recherche={}'.format(system_id, recherche)
        url = ScreenScraper.URL_jeuRecherche + self._get_common_SS_URL() + url_tail
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if json_data is None or not status_dic['status']: return None
        self._dump_json_debug('ScreenScraper_gameSearch.json', json_data)


    def _is_ps3_eboot_path(self, rompath):
        """True only for RPCS3 disc-folder EBOOT.BIN paths.

        This intentionally does not catch arbitrary EBOOT.BIN files. The special
        handling is limited to .../PS3_GAME/USRDIR/EBOOT.BIN on the PS3 platform.
        """
        normalized = str(rompath).replace('\\', '/').rstrip('/').lower()
        return normalized.endswith('/ps3_game/usrdir/eboot.bin')

    def _get_ps3_folder_title(self, rompath):
        """Return the folder immediately above PS3_GAME as the PS3 game title."""
        normalized = str(rompath).replace('\\', '/').rstrip('/')
        parts = [part for part in normalized.split('/') if part]
        if len(parts) >= 4 and parts[-3].lower() == 'ps3_game' and parts[-2].lower() == 'usrdir' and parts[-1].lower() == 'eboot.bin':
            return parts[-4]
        return 'EBOOT'

    def _search_ps3_eboot(self, folder_title, platform, scraper_platform, status_dic):
        """PS3 RPCS3 disc-folder lookup using the game folder name, not EBOOT.BIN.

        EBOOT.BIN is only the executable inside a decrypted PS3 disc folder, so
        hashing/naming it as the ROM does not identify the game on ScreenScraper.
        This path is deliberately PS3-specific; all normal ROMs keep the original
        checksum-based lookup unchanged.
        """
        import re as _re

        variants = []

        def _add_variant(value):
            value = _re.sub(r'\s+', ' ', value).strip()
            if value and value not in variants:
                variants.append(value)

        _add_variant(folder_title)
        normalized = _re.sub(r'[_]+', ' ', folder_title)
        _add_variant(normalized)
        _add_variant(_re.sub(r'\s*-\s*', ' - ', normalized))
        _add_variant(_re.sub(r'\s*-\s*', ' ', normalized))

        # A common PS3 folder naming difference is Arabic vs Roman numerals
        # (for example "God Of War 3" vs "God of War III"). Keep this as a
        # fallback after the exact folder title so normal numbered titles win first.
        roman_map = {
            '2': 'II', '3': 'III', '4': 'IV', '5': 'V',
            '6': 'VI', '7': 'VII', '8': 'VIII', '9': 'IX', '10': 'X'
        }
        match = _re.search(r'(?<!\d)(10|[2-9])$', normalized)
        if match:
            roman = roman_map.get(match.group(1))
            if roman:
                _add_variant(normalized[:match.start()] + roman)

        logger.debug('ScreenScraper._search_ps3_eboot() PS3 folder-title lookup')
        logger.debug('ScreenScraper._search_ps3_eboot() title variants {}'.format(variants))

        for query_title in variants:
            encoded = quote_plus(query_title)
            logger.debug('ScreenScraper._search_ps3_eboot() jeuInfos attempt "system+romnom" title="{}"'.format(query_title))

            url_tail = '&systemeid={}&romnom={}'.format(scraper_platform, encoded)
            url = ScreenScraper.URL_jeuInfos + self._get_common_SS_URL() + url_tail
            json_data = self._retrieve_URL_as_JSON(url, status_dic)

            if not status_dic['status']:
                # HTTP 404 is already handled as a normal no-match.
                # Genuine errors and cancellation must stop the search.
                return None

            if not isinstance(json_data, dict):
                continue

            response = json_data.get('response', {})
            jeu_dic = response.get('jeu') if isinstance(response, dict) else None
            if not isinstance(jeu_dic, dict):
                continue

            game_id = jeu_dic.get('id')
            if not game_id:
                continue

            noms = jeu_dic.get('noms', [])
            title = query_title
            if isinstance(noms, list) and noms and isinstance(noms[0], dict):
                title = noms[0].get('text') or title

            logger.debug('ScreenScraper._search_ps3_eboot() matched id="{}" title="{}" from query="{}"'.format(
                game_id, title, query_title))

            # Match the cache contract used by the normal ScreenScraper path.
            jeu_dic['roms'] = []
            self._update_disk_cache(Scraper.CACHE_INTERNAL, self.cache_key, jeu_dic)

            candidate = self._new_candidate_dic()
            candidate['id'] = str(game_id)
            candidate['display_name'] = title
            candidate['platform'] = platform
            candidate['scraper_platform'] = scraper_platform
            candidate['order'] = 1
            return [candidate]

        logger.debug('ScreenScraper._search_ps3_eboot() no PS3 folder-title variant matched')
        return []

    def _search_windows_shortcut(self, search_term, rombase_noext, platform, scraper_platform, status_dic):
        """Resolve Windows .lnk games by title without hashing the shortcut.

        Exact title is always tried first. If that fails, conservative variants are
        generated for the naming patterns commonly used by PC collections: trailing
        parenthetical labels, punctuation, a collection-order number between a
        franchise prefix and game subtitle, and a missing leading article. If more
        than one distinct ScreenScraper game is found, ask the user instead of
        guessing. If no automatic variant matches, offer one manual title entry as
        a last-resort fallback rather than silently skipping the game.
        """
        import re as _re

        # AKL supplies search_term after applying its Automatic/Manual search-term
        # setting. Respect it here; older Windows .lnk code accidentally ignored it.
        requested_title = (search_term or rombase_noext or '').strip()

        def _make_variants(title):
            variants = []

            def _add(value):
                value = _re.sub(r'\s+', ' ', value or '').strip()
                if value and value not in variants:
                    variants.append(value)

            _add(title)
            normalized = _re.sub(r'[_]+', ' ', title)
            _add(normalized)
            _add(_re.sub(r'\s*-\s*', ' - ', normalized))
            _add(_re.sub(r'\s*-\s*', ' ', normalized))

            # Reuse the common ScreenScraper title-search variants so Windows
            # shortcuts benefit from the same conservative title normalization
            # used by the general jeuRecherche fallback.
            for common_variant in self._get_title_search_variants(
                    normalized,
                    platform):
                _add(common_variant)

            # Parenthetical text in this collection is often an edition/DLC/note,
            # e.g. "... (The Path Home)". Keep the original first, then try without it.
            no_paren = _re.sub(r'\s*\([^()]*\)\s*$', '', normalized).strip()
            _add(no_paren)

            # A missing leading article is common in filenames (Witcher -> The Witcher).
            # This is only an additional lookup; it never renames the AKL ROM itself.
            bases = list(variants)
            for base in bases:
                if base and not _re.match(r'(?i)^the\s+', base):
                    _add('The ' + base)

            # Collection-order pattern: "Batman 1 Arkham Origins" or
            # "Tomb Raider 3 Shadow Of The Tomb Raider". Do not destructively remove
            # numbers; generate fallbacks while preserving the exact title first.
            bases = list(variants)
            for base in bases:
                m = _re.match(r'^(.+?)\s+([1-9]\d?)\s+(.+)$', base)
                if not m:
                    continue
                prefix, number, suffix = m.groups()
                # Preserve a real sequel number but restore likely subtitle punctuation.
                _add('{} {}: {}'.format(prefix, number, suffix))
                # Treat the number as collection ordering.
                _add('{} {}'.format(prefix, suffix))
                _add('{}: {}'.format(prefix, suffix))
                _add('{} - {}'.format(prefix, suffix))
                # Some filenames prepend both franchise + order to the actual title.
                # Only use this as a late fallback.
                if len(suffix.split()) >= 2:
                    _add(suffix)

            return variants

        def _lookup_title(query_title):
            encoded = quote_plus(query_title)
            logger.debug('ScreenScraper._search_windows_shortcut() jeuInfos attempt "system+romnom" title="{}"'.format(
                query_title))
            url_tail = '&systemeid={}&romnom={}'.format(scraper_platform, encoded)
            url = ScreenScraper.URL_jeuInfos + self._get_common_SS_URL() + url_tail
            json_data = self._retrieve_URL_as_JSON(url, status_dic)

            if not status_dic['status']:
                # Preserve genuine API errors and cancellation.
                return None
            if not isinstance(json_data, dict):
                return None

            response = json_data.get('response', {})
            jeu_dic = response.get('jeu') if isinstance(response, dict) else None
            if not isinstance(jeu_dic, dict):
                return None

            game_id = jeu_dic.get('id')
            if not game_id:
                return None

            noms = jeu_dic.get('noms', [])
            title = query_title
            if isinstance(noms, list) and noms and isinstance(noms[0], dict):
                title = noms[0].get('text') or title

            candidate = self._new_candidate_dic()
            candidate['id'] = str(game_id)
            candidate['display_name'] = title
            candidate['platform'] = platform
            candidate['scraper_platform'] = scraper_platform
            candidate['order'] = 1
            return candidate, jeu_dic

        def _search_variants(title):
            variants = _make_variants(title)
            logger.debug('ScreenScraper._search_windows_shortcut() title variants {}'.format(variants))
            matches = []
            seen_ids = set()

            for index, query_title in enumerate(variants):
                result = _lookup_title(query_title)
                if not status_dic['status']:
                    return []
                if not result:
                    continue
                candidate, jeu_dic = result
                game_id = candidate['id']
                if game_id in seen_ids:
                    continue
                seen_ids.add(game_id)
                logger.debug('ScreenScraper._search_windows_shortcut() matched id="{}" title="{}" from query="{}"'.format(
                    game_id, candidate['display_name'], query_title))
                matches.append((candidate, jeu_dic))

                # Exact requested-title match is high confidence; preserve the fast
                # fully-automatic behavior that already works for most PC games.
                if index == 0:
                    return matches

            return matches

        logger.debug('ScreenScraper._search_windows_shortcut() production Windows title lookup')
        logger.debug(
            'ScreenScraper._search_windows_shortcut() requested title "{}"'.format(
                requested_title
            )
        )

        # First try the high-confidence jeuInfos title variants. Return every
        # distinct match in priority order and let AKL's ScrapeStrategy decide
        # whether to automatically select the first candidate or present the
        # candidate list to the user.
        matches = _search_variants(requested_title)
        if not status_dic['status']:
            return None

        if matches:
            candidate_list = []

            for order, item in enumerate(matches, 1):
                candidate, jeu_dic = item
                candidate['order'] = order
                candidate_list.append(candidate)

            logger.debug(
                'ScreenScraper._search_windows_shortcut() '
                'returning {} jeuInfos candidate(s) to AKL'.format(
                    len(candidate_list)
                )
            )

            # If there is only one result, cache its complete jeuInfos response.
            # For multiple candidates we must wait until AKL selects one, so that
            # metadata/assets correspond to the selected candidate.
            if len(matches) == 1:
                candidate, jeu_dic = matches[0]
                jeu_dic['roms'] = []
                self._update_disk_cache(
                    Scraper.CACHE_INTERNAL,
                    self.cache_key,
                    jeu_dic
                )

            return candidate_list

        # No jeuInfos title variant matched. Use ScreenScraper's title-search API.
        # This returns candidates only; AKL owns automatic/manual game selection.
        logger.debug(
            'ScreenScraper._search_windows_shortcut() '
            'no exact title variant matched; searching jeuRecherche '
            'for close candidates "{}"'.format(requested_title)
        )

        close_candidates = self._search_candidates_jeuRecherche(
            search_term,
            requested_title,
            platform,
            scraper_platform,
            status_dic
        )

        if not status_dic['status']:
            return None

        if close_candidates:
            logger.debug(
                'ScreenScraper._search_windows_shortcut() '
                'returning {} jeuRecherche candidate(s) to AKL'.format(
                    len(close_candidates)
                )
            )
            return close_candidates

        logger.debug(
            'ScreenScraper._search_windows_shortcut() '
            'no Windows title candidates found'
        )
        return []

    def _ensure_selected_game_cached(self, status_dic):
        """Fetch jeuInfos by the AKL-selected ScreenScraper game ID when needed."""
        if self._check_disk_cache(Scraper.CACHE_INTERNAL, self.cache_key):
            return True

        if not getattr(self, 'candidate', None):
            logger.error('ScreenScraper._ensure_selected_game_cached() No selected candidate.')
            return False

        game_id = str(self.candidate.get('id', ''))
        if not game_id:
            logger.error('ScreenScraper._ensure_selected_game_cached() Selected candidate has no game ID.')
            return False

        logger.debug('ScreenScraper._ensure_selected_game_cached() Fetching selected game ID "{}"'.format(game_id))
        url_tail = '&gameid={}'.format(quote_plus(game_id))
        url = ScreenScraper.URL_jeuInfos + self._get_common_SS_URL() + url_tail
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        if not status_dic['status'] or json_data is None:
            return False

        jeu_dic = json_data.get('response', {}).get('jeu')
        if not isinstance(jeu_dic, dict):
            logger.error('ScreenScraper._ensure_selected_game_cached() jeuInfos returned no game object.')
            return False

        # ROM data is not needed for metadata/assets and can be very large.
        jeu_dic['roms'] = []
        self._update_disk_cache(Scraper.CACHE_INTERNAL, self.cache_key, jeu_dic)
        logger.debug('ScreenScraper._ensure_selected_game_cached() Cached selected game ID "{}"'.format(game_id))
        return True

    def _get_title_search_variants(self, title, platform):
        """Build conservative title variants for ScreenScraper name searches."""
        import re as _re

        variants = []

        def _add(value):
            value = _re.sub(r'\s+', ' ', value).strip()
            if value and value not in variants:
                variants.append(value)

        # Always try the ROM filename/title exactly as supplied first.
        _add(title)

        # Normalize underscores to spaces.
        normalized = title.replace('_', ' ')
        _add(normalized)

        # Normalize ampersands and "and" because collection filenames and
        # ScreenScraper titles commonly use different forms.
        if '&' in normalized:
            _add(
                _re.sub(
                    r'\s*&\s*',
                    ' and ',
                    normalized
                )
            )
        elif _re.search(r'\band\b', normalized, flags=_re.IGNORECASE):
            _add(
                _re.sub(
                    r'\band\b',
                    '&',
                    normalized,
                    flags=_re.IGNORECASE
                )
            )

        # Normalize separators while keeping the wording intact.
        no_separator = _re.sub(r'\s*[:\-]\s*', ' ', normalized)
        _add(no_separator)

        # Try likely subtitle separators at the first " The " boundary.
        # Example:
        # Legend Of Zelda The Wind Waker HD
        # -> Legend Of Zelda: The Wind Waker HD
        match = _re.search(r'\s+The\s+', no_separator, flags=_re.IGNORECASE)
        if match:
            left = no_separator[:match.start()].strip()
            right = no_separator[match.start():].strip()

            _add('{}: {}'.format(left, right))
            _add('{} - {}'.format(left, right))

        # Some databases store leading articles at the end of the title
        # (for example "The Example Game" -> "Example Game, The").
        article_match = _re.match(
            r'^(the|a|an)\s+(.+)$',
            no_separator,
            flags=_re.IGNORECASE
        )

        if article_match:
            article = article_match.group(1)
            remainder = article_match.group(2).strip()
            _add('{}, {}'.format(remainder, article.title()))
        else:
            _add('The ' + no_separator)
            _add('{}, The'.format(no_separator))

        # Some collection filenames include a Roman-numeral franchise/order
        # marker that ScreenScraper omits from a subtitle-style database title.
        #
        # Example:
        #   Grand Theft Auto IV Episodes From Liberty City
        #       -> Grand Theft Auto Episodes From Liberty City
        #       -> Grand Theft Auto - Episodes From Liberty City
        #
        # Keep the original title first and only generate these as fallbacks.
        roman_match = _re.match(
            r'^(.+?)\s+(II|III|IV|V|VI|VII|VIII|IX|X)\s+(.+)$',
            no_separator,
            flags=_re.IGNORECASE
        )

        if roman_match:
            prefix = roman_match.group(1).strip()
            suffix = roman_match.group(3).strip()

            # Avoid generating dangerously broad variants.
            if len(prefix.split()) >= 2 and len(suffix.split()) >= 2:
                _add('{} {}'.format(prefix, suffix))
                _add('{}: {}'.format(prefix, suffix))
                _add('{} - {}'.format(prefix, suffix))

        # ScreenScraper's title search sometimes works better with the
        # distinctive subtitle than with the complete franchise title.
        #
        # Generate a conservative shortened form when the title contains an
        # "of" phrase. Example:
        #
        #   Legend Of Zelda Majora's Mask
        #       -> Majora's Mask
        #
        # Keep this late in the variant list so complete-title searches are
        # always preferred.
        words = no_separator.split()

        for index, word in enumerate(words):
            if word.lower() == 'of' and index > 0:
                # Treat the word immediately following "of" as the final word
                # of the franchise/prefix portion and try the remaining text.
                subtitle_start = index + 2

                if subtitle_start < len(words):
                    shortened = ' '.join(words[subtitle_start:]).strip()

                    # Avoid overly broad one-word searches.
                    if len(shortened.split()) >= 2:
                        _add(shortened)

                        # Nintendo 3DS releases are sometimes stored by ScreenScraper
                        # with a "3D" suffix that is absent from the ROM filename.
                        if (
                                platform == 'Nintendo 3DS' and
                                not _re.search(
                                    r'\b3d\b',
                                    shortened,
                                    flags=_re.IGNORECASE)
                        ):
                            _add(shortened + ' 3D')

                break

        return variants

    def _get_virtual_title_search_variants(self, title, platform):
        """Add conservative Steam/virtual-game edition fallbacks."""
        import re as _re

        variants = self._get_title_search_variants(title, platform)

        def _add(value):
            value = _re.sub(r'\s+', ' ', value).strip()
            if value and value not in variants:
                variants.append(value)

        # Preserve all existing variants before trying simplified titles.
        cleaned = _re.sub(r'[\u00AE\u2122]', '', title).strip()
        _add(cleaned)

        # Remove edition labels from the end, one at a time.
        current = cleaned
        suffixes = (
            r'\s*[-:]?\s*Remastered\s*$',
            r'\s+Edition\s*$',
        )

        for pattern in suffixes:
            shortened = _re.sub(
                pattern,
                '',
                current,
                flags=_re.IGNORECASE
            ).strip()
            if shortened != current:
                current = shortened
                _add(current)

        return variants

    def _search_candidates_jeuInfos(self, rom_FN:io.FileName, platform, scraper_platform, status_dic):
        # --- Test data ---
        # * Example from ScreenScraper API info page.
        #   #crc=50ABC90A&systemeid=1&romtype=rom&romnom=Sonic%20The%20Hedgehog%202%20(World).zip&romtaille=749652
        # * Note that if the CRC is all zeros and the filesize also 0 it seems to work.
        #   Also, if no file extension is passed it seems to work. Looks like SS is capable of
        #   fuzzy searches to some degree.
        # * If rom_type = 'rom' SS returns gargabe for CD-based platforms like Playstation.

        # ISO-based platform set.
        # This must be moved somewhere else...
        ISO_platform_set = set([
            'Fujitsu FM Towns Marty',
            'NEC PC Engine CDROM2',
            'NEC TurboGrafx CD',
            'Nintendo GameCube',
            'Nintendo Wii',
            'Sega Dreamcast',
            'Sega Saturn',
            'Sony PlayStation',
            'Sony PlayStation 2',
            'Sony PlayStation Portable',
        ])

        # --- IMPORTANT ---
        # ScreenScraper requires all CRC, MD5 and SHA1 and the correct file size of the
        # files scraped.
        if self.debug_checksums_flag:
            # Use fake checksums when developing the scraper with fake 0-sized files.
            logger.info('Using debug checksums and not computing real ones.')
            checksums = {
                'crc'  : self.debug_crc, 'md5'  : self.debug_md5, 'sha1' : self.debug_sha1,
                'size' : self.debug_size, 'rom_name' : rom_FN.getBase(),
            }
        else:
            checksums = self._get_SS_checksum(rom_FN)
            if checksums is None:
                status_dic['status'] = False
                status_dic['msg'] = 'Error computing file checksums.'
                return None

        # --- Actual data for scraping in AKL ---
        # Change rom_type for ISO-based platforms
        rom_type = 'iso' if platform in ISO_platform_set else 'rom'
        system_id = scraper_platform
        crc_str = checksums['crc']
        md5_str = checksums['md5']
        sha1_str = checksums['sha1']
        # rom_name = urllib.quote(checksums['rom_name'])
        rom_name = quote_plus(checksums['rom_name'])
        rom_size = checksums['size']
        # logger.debug('ScreenScraper._search_candidates_jeuInfos() ssid       "{}"'.format(self.ssid))
        # logger.debug('ScreenScraper._search_candidates_jeuInfos() ssid       "{}"'.format('***'))
        # logger.debug('ScreenScraper._search_candidates_jeuInfos() sspassword "{}"'.format(self.sspassword))
        # logger.debug('ScreenScraper._search_candidates_jeuInfos() sspassword "{}"'.format('***'))
        logger.debug('ScreenScraper._search_candidates_jeuInfos() rom_type   "{}"'.format(rom_type))
        logger.debug('ScreenScraper._search_candidates_jeuInfos() system_id  "{}"'.format(system_id))
        logger.debug('ScreenScraper._search_candidates_jeuInfos() crc_str    "{}"'.format(crc_str))
        logger.debug('ScreenScraper._search_candidates_jeuInfos() md5_str    "{}"'.format(md5_str))
        logger.debug('ScreenScraper._search_candidates_jeuInfos() sha1_str   "{}"'.format(sha1_str))
        logger.debug('ScreenScraper._search_candidates_jeuInfos() rom_name   "{}"'.format(rom_name))
        logger.debug('ScreenScraper._search_candidates_jeuInfos() rom_size   "{}"'.format(rom_size))

        # --- Build URL and retrieve JSON ---
        url_tail = '&romtype={}&systemeid={}&crc={}&md5={}&sha1={}&romnom={}&romtaille={}'.format(
            rom_type, system_id, crc_str, md5_str, sha1_str, rom_name, rom_size)
        url = ScreenScraper.URL_jeuInfos + self._get_common_SS_URL() + url_tail
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        # If status_dic mark an error there was an exception. Return None.
        if not status_dic['status']: return None
        # If no games were found status_dic['status'] is True and json_data is None.
        # Return empty list of candidates.
        if json_data is None: return []
        self._dump_json_debug('ScreenScraper_gameInfo.json', json_data)

        # --- Print some info ---
        jeu_dic = json_data['response']['jeu']
        id_str = str(jeu_dic['id'])
        title = jeu_dic['noms'][0]['text']
        logger.debug('Game "{}" (ID {})'.format(title, id_str))
        logger.debug('Number of ROMs {} / Number of assets {}'.format(
            len(jeu_dic.get('roms') or []), len(jeu_dic.get('medias') or [])))

        # --- Build candidate_list from ScreenScraper jeu_dic returned by jeuInfos.php ---
        # SS returns one candidate or no candidate.
        candidate = self._new_candidate_dic()
        candidate['id'] = id_str
        candidate['display_name'] = title
        candidate['platform'] = platform
        candidate['scraper_platform'] = scraper_platform
        candidate['order'] = 1

        # --- Add candidate jeu_dic to the internal cache ---
        logger.debug('ScreenScraper._search_candidates_jeuInfos() Adding to internal cache "{}"'.format(
            self.cache_key))
        # IMPORTANT Do not clean URLs. There could be problems reconstructing some URLs.
        # self._clean_JSON_for_dumping(jeu_dic)
        # Remove the ROM information to decrease the size of the SS internal cache.
        # ROM information in SS is huge.
        jeu_dic['roms'] = []
        self._update_disk_cache(Scraper.CACHE_INTERNAL, self.cache_key, jeu_dic)

        return [ candidate ]

    # Call to ScreenScraper jeuRecherche.php.
    # ScreenScraper title-search fallback used when the normal
    # checksum/filename-based jeuInfos lookup returns no candidate.
    def _search_candidates_jeuRecherche(
            self, search_term, rombase_noext,
            platform, scraper_platform, status_dic,
            virtual_game=False, strict_title_match=False):

        logger.debug(
            'ScreenScraper._search_candidates_jeuRecherche() '
            'Calling jeuRecherche.php...'
        )

        system_id = scraper_platform
        if virtual_game:
            variants = self._get_virtual_title_search_variants(
                rombase_noext, platform
            )
        else:
            variants = self._get_title_search_variants(
                rombase_noext, platform
            )

        logger.debug(
            'ScreenScraper._search_candidates_jeuRecherche() '
            'title variants {}'.format(variants)
        )

        candidate_list = []
        seen_ids = set()

        for query_title in variants:
            recherche = quote_plus(query_title)

            logger.debug(
                'ScreenScraper._search_candidates_jeuRecherche() '
                'system_id="{}" recherche="{}"'.format(
                    system_id, query_title
                )
            )

            url_tail = '&systemeid={}&recherche={}'.format(
                system_id, recherche
            )
            url = (
                ScreenScraper.URL_jeuRecherche +
                self._get_common_SS_URL() +
                url_tail
            )

            json_data = self._retrieve_URL_as_JSON(
                url, status_dic
            )

            # A real API/network error should stop the fallback search.
            # ScreenScraper 404/no-result responses already leave status
            # successful and are handled below as an empty result.
            if not status_dic['status']:
                return None

            if not isinstance(json_data, dict):
                continue

            response = json_data.get('response', {})
            if not isinstance(response, dict):
                continue

            jeu_list = response.get('jeux', [])
            if not isinstance(jeu_list, list):
                continue

            # Temporary diagnostics: report structure without logging credentials.
            logger.debug(
                'ScreenScraper.jeuRecherche() response keys: {}'.format(
                    sorted(response.keys())
                )
            )
            logger.debug(
                'ScreenScraper.jeuRecherche() jeux type: {}'.format(
                    type(jeu_list).__name__
                )
            )
            if jeu_list:
                first_result = jeu_list[0]
                logger.debug(
                    'ScreenScraper.jeuRecherche() first result type: {}'.format(
                        type(first_result).__name__
                    )
                )
                if isinstance(first_result, dict):
                    logger.debug(
                        'ScreenScraper.jeuRecherche() first result keys: {}'.format(
                            sorted(first_result.keys())
                        )
                    )

            logger.debug(
                'ScreenScraper._search_candidates_jeuRecherche() '
                'variant "{}" returned {} result(s)'.format(
                    query_title, len(jeu_list)
                )
            )

            for jeu_dic in jeu_list:
                if not isinstance(jeu_dic, dict):
                    continue

                game_id = jeu_dic.get('id')
                if not game_id:
                    logger.debug(
                        'ScreenScraper._search_candidates_jeuRecherche() '
                        'Ignoring result without game ID for "{}"'.format(
                            query_title
                        )
                    )
                    continue

                game_id = str(game_id)

                if game_id in seen_ids:
                    continue

                noms = jeu_dic.get('noms', [])
                title = query_title

                if strict_title_match:
                    matching_names = [
                        name.get('text')
                        for name in noms
                        if isinstance(noms, list)
                        and isinstance(name, dict)
                        and match_title(rombase_noext, name.get('text'))
                    ] if isinstance(noms, list) else []

                    if not matching_names:
                        logger.debug(
                            'ScreenScraper._search_candidates_jeuRecherche() '
                            'Rejecting game ID "{}": title does not match "{}"'.format(
                                game_id, rombase_noext
                            )
                        )
                        continue

                    title = matching_names[0]
                elif (
                    isinstance(noms, list) and
                    noms and
                    isinstance(noms[0], dict)
                ):
                    title = noms[0].get('text') or title

                candidate = self._new_candidate_dic()
                candidate['id'] = game_id
                candidate['display_name'] = title
                candidate['platform'] = platform
                candidate['scraper_platform'] = scraper_platform
                candidate['order'] = len(candidate_list) + 1

                candidate_list.append(candidate)
                seen_ids.add(game_id)

            if virtual_game and candidate_list:
                break

        logger.debug(
            'ScreenScraper._search_candidates_jeuRecherche() '
            'Returning {} unique candidate(s)'.format(
                len(candidate_list)
            )
        )

        if not virtual_game and status_dic['status'] and not candidate_list:
            logger.debug(
                'ScreenScraper._search_candidates_jeuRecherche() '
                'No exact-title candidates. Trying validated fallback.'
            )

            candidate_list = self._search_validated_fallback(
                rombase_noext,
                platform,
                scraper_platform,
                status_dic
            )

        return candidate_list

    def _search_validated_fallback(
            self, original_title, platform, scraper_platform, status_dic):
        """Search shorter titles, accepting only verified game-title matches."""

        queries = get_fallback_queries(original_title)

        logger.debug(
            'ScreenScraper._search_validated_fallback() queries {}'.format(
                queries
            )
        )

        for query_title in queries:
            url_tail = '&systemeid={}&recherche={}'.format(
                scraper_platform, quote_plus(query_title)
            )

            url = (
                ScreenScraper.URL_jeuRecherche +
                self._get_common_SS_URL() +
                url_tail
            )

            json_data = self._retrieve_URL_as_JSON(url, status_dic)

            if not status_dic['status']:
                return None

            if not isinstance(json_data, dict):
                continue

            response = json_data.get('response', {})

            if not isinstance(response, dict):
                continue

            games = response.get('jeux', [])

            if not isinstance(games, list):
                continue

            validated = []
            seen_ids = set()

            for game in games:
                if not isinstance(game, dict):
                    continue

                game_id = game.get('id')

                if not game_id:
                    continue

                names = game.get('noms', [])

                if not isinstance(names, list):
                    continue

                matching_names = [
                    name.get('text')
                    for name in names
                    if isinstance(name, dict)
                    and match_title(original_title, name.get('text'))
                ]

                if not matching_names:
                    continue

                game_id = str(game_id)

                if game_id in seen_ids:
                    continue

                candidate = self._new_candidate_dic()
                candidate['id'] = game_id
                candidate['display_name'] = matching_names[0]
                candidate['platform'] = platform
                candidate['scraper_platform'] = scraper_platform
                candidate['order'] = len(validated) + 1

                validated.append(candidate)
                seen_ids.add(game_id)

                logger.debug(
                    'ScreenScraper._search_validated_fallback() '
                    'Accepted game ID "{}" title "{}"'.format(
                        game_id, matching_names[0]
                    )
                )

            if validated:
                return validated

        return []

    def _parse_meta_title(self, jeu_dic):
        try:
            # First search for the user preferred region.
            for n in jeu_dic['noms']:
                if n['region'] == self.user_region: return n['text']
            # If nothing found then search in the sorted list of regions.
            for region in ScreenScraper.region_list:
                for n in jeu_dic['noms']:
                    if n['region'] == region: return n['text']
        except KeyError:
            pass

        return constants.DEFAULT_META_TITLE

    def _parse_meta_year(self, jeu_dic):
        try:
            for n in jeu_dic['dates']:
                if n['region'] == self.user_region: return n['text'][0:4]
            for region in ScreenScraper.region_list:
                for n in jeu_dic['dates']:
                    if n['region'] == region: return n['text'][0:4]
        except KeyError:
            pass

        return constants.DEFAULT_META_YEAR

    # Use first genre only for now.
    def _parse_meta_genre(self, jeu_dic):
        try:
            genre_item = jeu_dic['genres'][0]
            for n in genre_item['noms']:
                if n['langue'] == self.user_language: return n['text']
            for language in ScreenScraper.language_list:
                for n in genre_item['noms']:
                    if n['langue'] == language: return n['text']
        except KeyError:
            pass

        return constants.DEFAULT_META_GENRE

    def _parse_meta_developer(self, jeu_dic):
        try:
            return jeu_dic['developpeur']['text']
        except KeyError:
            pass

        return constants.DEFAULT_META_DEVELOPER

    def _parse_meta_nplayers(self, jeu_dic):
        """Return the maximum supported local player count, if available."""
        players = jeu_dic.get('joueurs')
        if not isinstance(players, dict):
            return constants.DEFAULT_META_NPLAYERS

        value = players.get('text')
        if value is None:
            return constants.DEFAULT_META_NPLAYERS

        value = str(value).strip()
        if value.isdecimal():
            return value

        match = re.fullmatch(r'(\d+)\s*-\s*(\d+)', value)
        if match:
            return match.group(2)

        return constants.DEFAULT_META_NPLAYERS

    # Do not working at the moment.
    def _parse_meta_esrb(self, jeu_dic):
        if 'classifications' in jeu_dic:
            for classification in jeu_dic['classifications']:
                if classification['type'] == 'ESRB':
                    return classification['text']

        return constants.DEFAULT_META_ESRB

    def _parse_meta_plot(self, jeu_dic):
        try:
            for n in jeu_dic['synopsis']:
                if n['langue'] == self.user_language: return n['text']
            for language in ScreenScraper.language_list:
                for n in jeu_dic['synopsis']:
                    if n['langue'] == language: return n['text']
        except KeyError:
            pass

        return constants.DEFAULT_META_PLOT

    # Get ALL available assets for game. Returns all assets found in the jeu_dic dictionary.
    # It is not necessary to cache this function because all the assets can be easily
    # extracted from jeu_dic.
    #
    # Assets are returned in region-preference order so AKL automatic scraping, which
    # selects the first returned asset, prefers the user's configured ScreenScraper region.
    # All candidates are still returned so manual scraping can choose any available asset.
    #
    # Region priority:
    #   1. User configured region
    #   2. World
    #   3. Nonregional media
    #   4. ScreenScraper
    #   5. Any remaining regions in their original order
    #
    # TODO: In the future ROM-specific region information could override the configured
    # ScreenScraper region for ROM sets containing games from multiple regions.
    def _retrieve_all_assets(self, jeu_dic, status_dic):
        asset_list = []
        medias_list = jeu_dic.get('medias') or []

        for media_dic in medias_list:
            # Find known asset types. ScreenScraper has really a lot of different assets.
            if media_dic['type'] in ScreenScraper.asset_name_mapping:
                asset_ID = ScreenScraper.asset_name_mapping[media_dic['type']]
            else:
                # Skip unknown assets.
                continue

            # Build thumb URL.
            game_ID = jeu_dic['id']
            region = media_dic['region'] if 'region' in media_dic else ''
            media_type = media_dic['type']
            display_name = media_type + ' ' + region if region else media_type

            url_thumb_b = '?gameid={}&media={}&region={}'.format(
                game_ID, media_type, region)
            url_thumb_c = '&hd=0&num=&version=&maxwidth=338&maxheight=190'
            url_thumb = ScreenScraper.URL_image + url_thumb_b + url_thumb_c

            # Create asset dictionary.
            asset_data = self._new_assetdata_dic()
            asset_data['asset_ID'] = asset_ID
            asset_data['display_name'] = display_name
            asset_data['url_thumb'] = str(url_thumb)
            asset_data['url'] = media_dic['url']

            # Keep the ScreenScraper region so candidates can be sorted according
            # to the user's configured region preference.
            asset_data['SS_region'] = region

            # Special ScreenScraper field to resolve URL extension later.
            asset_data['SS_format'] = media_dic['format']
            asset_list.append(asset_data)

        # AKL automatic asset scraping selects index 0 from the returned candidate
        # list. Sort candidates so the configured ScreenScraper region is preferred
        # without removing any alternatives used by manual scraping.
        def _asset_region_priority(asset_data):
            region = asset_data.get('SS_region', '')

            if region == self.user_region:
                return 0
            if region == 'wor':
                return 1
            if not region:
                return 2
            if region == 'ss':
                return 3

            return 4

        asset_list.sort(key=_asset_region_priority)

        return asset_list

    # 1) If rom_checksums_FN is a ZIP file and contains one and only one file, then consider that
    #    file the ROM, decompress in memory and calculate the checksums.
    # 2) If rom_checksums_FN is a standard file or 1) fails then calculate the checksums of
    #    the file.
    # 3) Return a checksums dictionary if everything is OK. Return None in case of any error.
    def _get_SS_checksum(self, rom_checksums_FN:io.FileName):

        f_basename = rom_checksums_FN.getBase()
        f_path = rom_checksums_FN.getPath()
        logger.debug('_get_SS_checksum() Processing "{}"'.format(f_path))
        if f_basename.lower().endswith('.zip'):
            logger.debug('_get_SS_checksum() ZIP file detected.')
            if not zipfile.is_zipfile(f_path):
                logger.error('zipfile.is_zipfile() returns False. Bad ZIP file.')
                return None
            else:
                logger.debug('_get_SS_checksum() ZIP file seems to be correct.')
            zip = zipfile.ZipFile(f_path)
            namelist = zip.namelist()
            # log_variable('namelist', namelist)
            if len(namelist) == 1:
                logger.debug('_get_SS_checksum() ZIP file has one file only.')
                logger.debug('_get_SS_checksum() Decompressing file "{}"'.format(namelist[0]))
                file_bytes = zip.read(namelist[0])
                logger.debug('_get_SS_checksum() Decompressed size is {} bytes'.format(len(file_bytes)))
                checksums = io.misc_calculate_stream_checksums(file_bytes)
                checksums['rom_name'] = namelist[0]
                logger.debug('_get_SS_checksum() ROM name is "{}"'.format(checksums['rom_name']))
                return checksums
            else:
                logger.debug('_get_SS_checksum() ZIP file has {} files.'.format(len(namelist)))
                logger.debug('_get_SS_checksum() Computing checksum of whole ZIP file.')
        else:
            logger.debug('_get_SS_checksum() File is not ZIP. Computing checksum of whole file.')
        # Otherwise calculate checksums of the whole file
        checksums = io.misc_calculate_checksums(rom_checksums_FN)
        if checksums:
            checksums['rom_name'] = f_basename
            logger.debug('_get_SS_checksum() ROM name is "{}"'.format(checksums['rom_name']))

        return checksums

    # ScreenScraper URLs have the developer password and the user password.
    # Clean URLs for safe logging.
    def _clean_URL_for_log(self, url):
        # --- Keep things simple! ---
        clean_url = url
        # --- Basic cleaning ---
        # clean_url = re.sub('devid=[^&]*&', 'devid=***&', clean_url)
        # clean_url = re.sub('devpassword=[^&]*&', 'devpassword=***&', clean_url)
        # clean_url = re.sub('ssid=[^&]*&', 'ssid=***&', clean_url)
        # clean_url = re.sub('sspassword=[^&]*&', 'sspassword=***&', clean_url)
        # clean_url = re.sub('sspassword=[^&]*$', 'sspassword=***', clean_url)
        # --- Mr Propoer. SS URLs are very long ---
        clean_url = re.sub('devid=[^&]*&', '', clean_url)
        clean_url = re.sub('devid=[^&]*$', '', clean_url)
        clean_url = re.sub('devpassword=[^&]*&', '', clean_url)
        clean_url = re.sub('devpassword=[^&]*$', '', clean_url)
        clean_url = re.sub('softname=[^&]*&', '', clean_url)
        clean_url = re.sub('softname=[^&]*$', '', clean_url)
        clean_url = re.sub('output=[^&]*&', '', clean_url)
        clean_url = re.sub('output=[^&]*$', '', clean_url)
        clean_url = re.sub('ssid=[^&]*&', '', clean_url)
        clean_url = re.sub('ssid=[^&]*$', '', clean_url)
        clean_url = re.sub('sspassword=[^&]*&', '', clean_url)
        clean_url = re.sub('sspassword=[^&]*$', '', clean_url)

        # log_variable('url', url)
        # log_variable('clean_url', clean_url)

        return clean_url

    # Reimplementation of base class method.
    # ScreenScraper needs URL cleaning in JSON before dumping because URL have passwords.
    # Only clean data if JSON file is dumped.

    def _dump_json_debug(self, file_name, json_data):
        if not self.dump_file_flag:
            return

        self._clean_JSON_for_dumping(json_data)
        super(ScreenScraper, self)._dump_json_debug(file_name, json_data)

    # JSON recursive iterator generator. Keeps also track of JSON keys.
    # yield from added in Python 3.3
    # https://stackoverflow.com/questions/38397285/iterate-over-all-items-in-json-object
    # https://stackoverflow.com/questions/14692690/access-nested-dictionary-items-via-a-list-of-keys
    def _recursive_iter(self, obj, keys = ()):
        if isinstance(obj, dict):
            for k, v in obj.items():
                # yield from self._recursive_iter(item)
                for k_t, v_t in self._recursive_iter(v, keys + (k,)):
                    yield k_t, v_t
        elif any(isinstance(obj, t) for t in (list, tuple)):
            for idx, item in enumerate(obj):
                # yield from recursive_iter(item, keys + (idx,))
                for k_t, v_t in self._recursive_iter(item, keys + (idx,)):
                    yield k_t, v_t
        else:
            yield keys, obj

    # Get a given data from a dictionary with position provided as a list (iterable)
    # Example maplist = ["b", "v", "y"] or ("b", "v", "y")
    def _getFromDict(self, dataDict, mapList):
        for k in mapList: dataDict = dataDict[k]

        return dataDict

    # Recursively cleans URLs in a JSON data structure for safe JSON file data dumping.
    def _clean_JSON_for_dumping(self, json_data):
        # --- Recursively iterate data ---
        # Do not modify dictionary when it is recursively iterated.
        URL_key_list = []
        logger.debug('ScreenScraper._clean_JSON_for_dumping() Cleaning JSON URLs.')
        for keys, item in self._recursive_iter(json_data):
            # logger.debug('{} "{}"'.format(keys, item))
            # logger.debug('Type item "{}"'.format(type(item)))
            # Skip non string objects.
            if not isinstance(item, str): continue
            if item.startswith('http'):
                # logger.debug('Adding URL "{}"'.format(item))
                URL_key_list.append(keys)

        # --- Do the actual cleaning ---
        for keys in URL_key_list:
            # logger.debug('Cleaning "{}"'.format(keys))
            url = self._getFromDict(json_data, keys)
            clean_url = self._clean_URL_for_log(url)
            # logger.debug('Cleaned  "{}"'.format(clean_url))
            self._setInDict(json_data, keys, clean_url)
        logger.debug('ScreenScraper._clean_JSON_for_dumping() Cleaned {} URLs'.format(len(URL_key_list)))

    # Set a given data in a dictionary with position provided as a list (iterable)
    def _setInDict(self, dataDict, mapList, value):
        for k in mapList[:-1]: dataDict = dataDict[k]
        dataDict[mapList[-1]] = value

    # Retrieve URL and decode JSON object.
    #
    # * When the API user/pass is not configured or invalid SS returns ...
    # * When the API number of calls is exhausted SS returns a HTTP 429 error code.
    # * When the API number of calls for the whole day is exhausted SS returns HTTP status code 430.
    #   In this case mark error in status_dic and return None.
    # * In case of any error/exception mark error in status_dic and return None.
    # * When the a game search is not succesfull SS returns a "HTTP Error 404: Not Found" error.
    #   In this case status_dic marks no error and return None.
    def _retrieve_URL_as_JSON(self, url, status_dic, retry=0):
        self._wait_for_API_request(2000)
        page_data_raw, http_code = net.get_URL(url, self._clean_URL_for_log(url))
        self.last_http_call = datetime.now()

        # --- Check HTTP error codes ---
        if http_code == 400:
            # Code 400 describes an error. See API description page.
            logger.debug('ScreenScraper._retrieve_URL_as_JSON() HTTP status 400: general error.')
            self._handle_error(status_dic, 'Bad HTTP status code {}'.format(http_code))
            return None
        elif http_code == 429 and retry < Scraper.RETRY_THRESHOLD:
            logger.debug('ScreenScraper._retrieve_URL_as_JSON() HTTP status 429: Limit exceeded.')
            # Number of requests limit, wait at least 2 minutes. Increments with every retry.
            amount_seconds = 120*(retry+1)
            wait_till_time = datetime.now() + timedelta(seconds=amount_seconds)
            msg = [
                    'You\'ve exceeded the max rate limit.'
                     f'Respect the website and wait at least till {wait_till_time}.'
                     'Want to stop scraping now instead?'
                ]
            auto_timer_ms = amount_seconds * 1000
            if not kodi.dialog_yesno_timer('\n'.join(msg), timer_ms=auto_timer_ms):
                amount_seconds = (datetime.now() - wait_till_time).total_seconds()
                self._wait_for_API_request(amount_seconds*1000)
                # waited long enough? Try again
                retry_after_wait = retry + 1
                return self._retrieve_URL_as_JSON(url, status_dic, retry_after_wait)
            else:
                self.scraper_disabled = True
                status_dic['status'] = False
                status_dic['dialog'] = kodi.KODI_MESSAGE_CANCEL
                return None
        elif http_code == 404:
            # Code 404 in SS means the ROM was not found. Return None but do not mark
            # error in status_dic.
            logger.debug('ScreenScraper._retrieve_URL_as_JSON() HTTP status 404: no candidates found.')
            return None
        elif http_code != 200:
            # Unknown HTTP status code.
            self._handle_error(status_dic, 'Bad HTTP status code {}'.format(http_code))
            return None
        # self._dump_file_debug('ScreenScraper_data_raw.txt', page_data_raw)

        # If page_data_raw is None at this point is because of an exception in net_get_URL()
        # which is not urllib2.HTTPError.
        if page_data_raw is None:
            self._handle_error(status_dic, 'Network error/exception in net_get_URL()')
            return None

        # Convert data to JSON.
        try:
            return json.loads(page_data_raw)
        except Exception as ex:
            logger.error('Error decoding JSON data from ScreenScraper.')

        # This point is reached if there was an exception decoding JSON.
        # Sometimes ScreenScraper API V2 returns badly formatted JSON. Try to fix this.
        # See https://github.com/muldjord/skyscraper/blob/master/src/screenscraper.cpp
        # The badly formatted JSON is at the end of the file, for example:
        #			],     <----- Here it should be a ']' and not '],'.
        #		}
        #	}
        #}
        logger.error('Trying to repair ScreenScraper raw data (Try 1).')
        new_page_data_raw = page_data_raw.replace('],\n\t\t}', ']\n\t\t}')
        try:
            return json.loads(new_page_data_raw)
        except Exception as ex:
            logger.error('Error decoding JSON data from ScreenScraper (Try 1).')

        # At the end of the JSON data file...
        #		},         <----- Here it should be a '}' and not '},'.
        #		}
        #	}
        #
        logger.error('Trying to repair ScreenScraper raw data (Try 2).')
        new_page_data_raw = page_data_raw.replace('\t\t},\n\t\t}', '\t\t}\n\t\t}')
        try:
            return json.loads(new_page_data_raw)
        except Exception as ex:
            logger.error('Error decoding JSON data from ScreenScraper (Try 2).')
            logger.error('Cannot decode JSON (invalid JSON returned). Dumping debug files...')
            scraper_cache_fn = io.FileName(self.scraper_cache_dir)
            file_path = scraper_cache_fn.pjoin('ScreenScraper_url.txt')
            file_path.writeAll(url)

            file_path = scraper_cache_fn.pjoin('ScreenScraper_page_data_raw.txt')
            file_path.writeAll(page_data_raw)

            self._handle_exception(ex, status_dic,
                'Error decoding JSON data from ScreenScraper (fixed version).')
            return None

    # All ScreenScraper URLs must have this arguments.
    def _get_common_SS_URL(self):
        url_SS = '?devid={}&devpassword={}&softname={}&output=json&ssid={}&sspassword={}'.format(
            base64.b64decode(self.dev_id).decode('utf-8'), base64.b64decode(self.dev_pass).decode('utf-8'),
            self.softname, self.ssid, self.sspassword)

        return url_SS

    # If less than TIME_WAIT_GET_ASSETS seconds have passed since the last call
    # to this function then wait TIME_WAIT_GET_ASSETS seconds.
    def _wait_for_asset_request(self):
        now = datetime.now()
        seconds_since_last_call = (now - self.last_get_assets_call).total_seconds()
        if seconds_since_last_call < ScreenScraper.TIME_WAIT_GET_ASSETS:
            logger.debug('SS._wait_for_asset_request() Sleeping to avoid overloading...')
            time.sleep(ScreenScraper.TIME_WAIT_GET_ASSETS)
        # Update waiting time for next call.
        self.last_get_assets_call = datetime.now()


# ------------------------------------------------------------------------------------------------
# Screenscraper supported platforms mapped to AKL platforms.
# ------------------------------------------------------------------------------------------------
DEFAULT_PLAT_SCREENSCRAPER = 0
def convert_AKL_platform_to_ScreenScraper(platform_long_name):
    matching_platform = platforms.get_AKL_platform(platform_long_name)
    if matching_platform.compact_name in AKL_compact_platform_Screenscraper_mapping:
        return AKL_compact_platform_Screenscraper_mapping[matching_platform.compact_name]

    if matching_platform.aliasof is not None and matching_platform.aliasof in AKL_compact_platform_Screenscraper_mapping:
        return AKL_compact_platform_Screenscraper_mapping[matching_platform.aliasof]

    # Platform not found.
    return DEFAULT_PLAT_SCREENSCRAPER

def convert_Screenscraper_platform_to_AKL_platform(self, screenscraper_platform):
    if screenscraper_platform in Screenscraper_AKL_compact_platform_mapping:
        platform_compact_name = Screenscraper_AKL_compact_platform_mapping[screenscraper_platform]
        return platforms.get_AKL_platform_by_compact(platform_compact_name)

    return platforms.get_AKL_platform_by_compact(platforms.PLATFORM_UNKNOWN_COMPACT)

AKL_compact_platform_Screenscraper_mapping = {
    '3do': 29,
    'cpc': 65,
    'a2600': 26,
    'a5200': 40,
    'a7800': 41,
    'atari-8bit': 43,
    'jaguar': 27,
    'jaguarcd': 171,
    'lynx': 28,
    'atari-st': 42,
    'wswan': 45,
    'wswancolor': 46,
    'loopy': 98,
    'pv1000': 74,
    'cvision': 48,
    'c16': 99,
    'c64': 66,
    'amiga': 64,
    'cd32': 130,
    'cdtv': 129,
    'vic20': 73,
    'arcadia2001': 94,
    'avision': 78,
    'scvision': 67,
    'channelf': 80,
    'fmtmarty': 97,
    'superacan': 100,
    'gp32': 101,
    'vectrex': 102,
    'gamemaster': 103,
    'lutro': 206,
    'tic80': 222,
    'odyssey2': 104,
    platforms.PLATFORM_MAME_COMPACT: 75,
    'ivision': 115,
    'msdos': 135,
    'msx': 113,
    'msx2': 116,
    'windows': 138,
    'xbox': 32,
    'xbox360': 33,
    'pce': 31,
    'pcecd': 114,
    'pcfx': 72,
    'sgx': 105,
    'n3ds': 17,
    'n64': 14,
    'n64dd': 122,
    'nds': 15,
    'ndsi': 15,
    'ereader': 119,
    'fds': 106,
    'gb': 9,
    'gba': 12,
    'gbcolor': 10,
    'gamecube': 13,
    'nes': 3,
    'pokemini': 211,
    'satellaview': 107,
    'snes': 4,
    'sufami': 108,
    'vb': 11,
    'wii': 16,
    'wiiu': 18,
    'switch': 225,
    'switch2': 296,
    'g7400': 104,
    'scummvm': 123,
    '32x': 19,
    'dreamcast': 23,
    'gamegear': 21,
    'sms': 2,
    'megadrive': 1,
    'megacd': 20,
    'saturn': 22,
    'sg1000': 109,
    'x68k': 79,
    'spectrum': 76,
    'zx81': 77,
    'neocd': 70,
    'ngp': 25,
    'ngpcolor': 82,
    'psx': 57,
    'ps2': 58,
    'ps3': 59,
    'psp': 61,
    'psvita': 62,
    'tigergame': 121,
    'vsmile': 120,
    'supervision': 207
}

Screenscraper_AKL_compact_platform_mapping = {}
for key, value in AKL_compact_platform_Screenscraper_mapping.items():
    Screenscraper_AKL_compact_platform_mapping[value] = key
