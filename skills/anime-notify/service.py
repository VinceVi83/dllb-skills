"""Anime-notify skill: scrapes livechart.me for the current season and notifies upcoming episodes."""

import os
import re
import sys
import time
import argparse
import subprocess
from bs4 import BeautifulSoup
from datetime import datetime, time as dt_time, timedelta
from common.conf_manager import cfg, Utils

import logging
logger = logging.getLogger(__name__)

class AnimeCard:
    """Anime Card Representation

    Role: Extracts and stores information about an anime from a web page.

    Methods:
        __init__(self, poster_div) : Initialize with the HTML div containing the anime card.
    """
    def __init__(self, poster_div):
        self.poster_div = poster_div
        self.article_parent = poster_div if getattr(poster_div, "name", None) == "article" else poster_div.find_parent("article")
        self.status = "none"
        if self.article_parent and self.article_parent.has_attr("data-library-status"):
            status_value = self.article_parent["data-library-status"].strip()
            if status_value:
                self.status = status_value

        self.name = "Unknown"
        if self.article_parent:
            title_link = self.article_parent.find("a", attrs={"data-anime-item-target": "preferredTitle"})
            if title_link:
                self.name = (title_link.get("title") or title_link.get_text(" ", strip=True)).strip()
            else:
                title_tag = self.article_parent.find("h3", class_="main-title")
                if title_tag and title_tag.a:
                    self.name = title_tag.a.text.strip()

        release_state = poster_div.find("a", class_="lc-anime-details-card__poster-overlays__release-state")
        episode_tag = release_state.find("div") if release_state else None
        schedule_info_tag = poster_div.find("div", class_="release-schedule-info")
        self.episode_info = (episode_tag.get_text(" ", strip=True) if episode_tag else
                             schedule_info_tag.get_text(" ", strip=True) if schedule_info_tag else "EP ?")
        img_tag = poster_div.find("img", {"data-anime-item-target": "poster"})
        if not img_tag:
            img_tag = poster_div.find("img", {"data-anime-card-target": "poster"})
        self.poster_url = img_tag.get("src") if img_tag else None
        time_tag = poster_div.find("time", attrs={"data-timestamp": True})
        if not time_tag:
            time_tag = poster_div.find("time", {"data-anime-card-target": "countdown"})
        if time_tag:
            self.countdown = time_tag.text.strip()
            self.timestamp = time_tag.get("data-timestamp")
        else:
            if self.article_parent and self.article_parent.has_attr("data-anime-item-premiere-value"):
                self.timestamp = self.article_parent["data-anime-item-premiere-value"]
                self.countdown = "Scheduled date"
            elif self.article_parent and self.article_parent.has_attr("data-premiere"):
                self.timestamp = self.article_parent["data-premiere"]
                self.countdown = "Scheduled date"
            else:
                self.countdown = "Unavailable"
                self.timestamp = None

        if self.timestamp:
            try:
                if int(self.timestamp) < time.time():
                    self.countdown = "Released"
            except ValueError:
                pass

SEASONS = ["winter", "spring", "summer", "fall"]

def _livechart_scrap(url="https://www.livechart.me/", out_dir=None, test_mode=False):
    current_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = out_dir or current_dir
    os.makedirs(out_dir, exist_ok=True)
    project_root = os.path.abspath(os.path.join(current_dir, "../.."))
    scraper_path = os.path.join(project_root, "skills", "scrap-url", "scrap_url.py")
    session_file = os.path.join(current_dir, "livechart.json")
    cmd = [
        sys.executable, scraper_path,
        "--url", url,
        "-s", session_file,
        "-o", out_dir
    ]
    if test_mode:
        cmd.append("-t")
    logger.info(f"Executing: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=False, text=True)
    if result.returncode != 0:
        logger.info(f"Error executing scraper. Return code: {result.returncode}")

def _previous_season_url():
    now = datetime.now()
    index = (now.month % 12) // 3
    year = now.year + (1 if now.month == 12 else 0)
    index -= 1
    if index < 0:
        index = 3
        year -= 1
    return f"https://www.livechart.me/{SEASONS[index]}-{year}/tv"

def _count_soon(animes, days=7):
    now = time.time()
    limit = now + days * 86400
    n = 0
    for a in animes.values():
        try:
            if a.timestamp and now <= int(a.timestamp) <= limit:
                n += 1
        except ValueError:
            pass
    return n

def _scrap_previous_season():
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prev_season")
    _livechart_scrap(url=_previous_season_url(), out_dir=out_dir)
    htmls = [f for f in os.listdir(out_dir) if f.endswith("_raw.html")]
    if not htmls:
        return []
    _, animes = _extract_and_filter_animes(os.path.join(out_dir, htmls[0]), hide_releases=False, sort_by_countdown=True)
    return list(animes.values())

def _extract_and_filter_animes(file_name, hide_releases=False, sort_by_countdown=False):
    if not os.path.exists(file_name):
        return [], {}

    with open(file_name, "r", encoding="utf-8") as f:
        soup = BeautifulSoup(f.read(), "html.parser")
    poster_containers = soup.select("article[data-anime-id]")
    if not poster_containers:
        poster_containers = soup.find_all("div", class_="poster-container", attrs={"data-anime-card-target": "posterContainer"})
    strict_statuses = ["watching", "planning", "considering"]
    extracted_animes = []
    for container in poster_containers:
        anime_obj = AnimeCard(container)
        if anime_obj.status in strict_statuses:
            if hide_releases and anime_obj.countdown == "Released":
                continue
            extracted_animes.append((anime_obj, container))
    if sort_by_countdown:
        def sort_key_timestamp(item):
            anime = item[0]
            if anime.countdown == "Released" or not anime.timestamp:
                return float('inf')
            try: return int(anime.timestamp)
            except ValueError: return float('inf')
        extracted_animes.sort(key=sort_key_timestamp)
    else:
        watching_list = [x for x in extracted_animes if x[0].status == "watching"]
        planning_list = [x for x in extracted_animes if x[0].status == "planning"]
        considering_list = [x for x in extracted_animes if x[0].status == "considering"]
        extracted_animes = watching_list + planning_list + considering_list

    filtered_divs_list = [item[1] for item in extracted_animes]
    animes_dict = {item[0].name: item[0] for item in extracted_animes}
    return filtered_divs_list, animes_dict


def _notif(anime):
    if not anime or not anime.timestamp:
        return

    mapping_sites = {
    }
    streaming_site = mapping_sites.get(anime.name, "[Streaming site]")

    discord_alert = (
        f"📢 **New Episode Available!**\n"
        f"🎬 The anime **{anime.name}** ({anime.episode_info}) is available on **{streaming_site}** !\n"
        f"{anime.poster_url}\n"
    )

    try:
        timestamp_cut = int(anime.timestamp)
    except ValueError:
        return

    cleaned_name = re.sub(r'[^a-zA-Z0-9\s-]', '', anime.name)
    cleaned_name = cleaned_name.replace(' ', '_')
    logger.info(f"Calling Utils.add_oneshot_task for {anime.name} at timestamp {timestamp_cut}")
    Utils.add_oneshot_task(
        task_id=f"notif_{cleaned_name}",
        function="mcp_server.send_discord_msg",
        date_or_timestamp=timestamp_cut,
        description=discord_alert,
        args=[discord_alert, 'notify-anime'],
        hidden="yes"
    )

def notify_new_anime():
    """
    Scans the anime list and triggers Discord notifications for any episodes
    scheduled to release today. If fewer than 5 animes release within 7 days,
    the previous season page is also checked (one step back only).
    """
    _livechart_scrap()
    _, dico_animes = _extract_and_filter_animes(target_file, hide_releases=False, sort_by_countdown=True)
    animes = list(dico_animes.values())

    if _count_soon(dico_animes) < 5:
        animes += _scrap_previous_season()

    today_start = datetime.now().timestamp()
    today_end = (datetime.now() + timedelta(days=1)).timestamp()
    for anime in animes:
        if anime.timestamp:
            try:
                anime_ts = int(anime.timestamp)
                if today_start <= anime_ts <= today_end:
                    _notif(anime)
            except ValueError:
                pass

target_file = "skills/anime-notify/www_livechart_me_raw.html"

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-t", action="store_true")
    args = parser.parse_args()
    now = time.time()

    if args.t:
        _, dico_animes = _extract_and_filter_animes(target_file, hide_releases=False, sort_by_countdown=True)
        valid_animes = [a for a in dico_animes.values() if a.timestamp]
        if valid_animes:
            closest_anime = min(valid_animes, key=lambda x: abs(int(x.timestamp) - now))
            _notif(closest_anime)
    else:
        notify_new_anime()
