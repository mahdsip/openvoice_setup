"""OVOS Common Play skill: Q104 (KBEQ-FM 104.3, Kansas City, country).

The station only streams to US listeners, so the audio comes through the
household's Tvheadend on tv.local (channel 301), which reaches it over a
NordVPN connection in Kansas City. The stream URL, including Tvheadend's
persistent auth code, lives in this skill's settings.json, not in the code:

    ~/.config/mycroft/skills/ovos-skill-q104.mahdsip/settings.json
    {"stream_url": "http://tv.local:9981/stream/channelnumber/301?auth=...&profile=pass"}

Speech recognition rarely writes "Q104" literally, so the matcher accepts the
usual variants: "q 104", "cu ciento cuatro", "kiu 104", "la radio de Kansas
City"...
"""
import re
import unicodedata
from os.path import dirname, join
from typing import Iterable

from ovos_utils import classproperty
from ovos_utils.log import LOG
from ovos_utils.ocp import MediaEntry, MediaType, PlaybackType
from ovos_utils.process_utils import RuntimeRequirements
from ovos_workshop.decorators.ocp import ocp_search
from ovos_workshop.skills.common_play import OVOSCommonPlaybackSkill

TITLE = "Q104 Kansas City"
ARTIST = "KBEQ-FM 104.3 · Country"
IMAGE = "https://cdn-profiles.tunein.com/s31683/images/logog.png"

_NUMBERS = {"ciento cuatro": "104", "cientocuatro": "104", "one oh four": "104", "one o four": "104"}
# q / cu / kiu / kyu / queue / cue followed by 104, or "104" right after "radio"/"emisora".
_Q104 = re.compile(r"\b(q|cu|ku|kiu|kyu|queue|cue|qu)\s*-?\s*104\b")
_BARE_104 = re.compile(r"\b(radio|emisora|cadena)\s+(la\s+)?104\b")
_KANSAS = re.compile(r"\bkansas(\s+city)?\b")


def normalize(text: str) -> str:
    """Lowercase, strip accents and punctuation, spell-out numbers -> digits."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    for words, digits in _NUMBERS.items():
        t = t.replace(words, digits)
    return re.sub(r"\s+", " ", t).strip()


def match_score(phrase: str, media_type: MediaType) -> int:
    """0-100 confidence that the phrase asks for Q104."""
    p = normalize(phrase)
    if _Q104.search(p):
        score = 95
    elif _KANSAS.search(p) and ("radio" in p or "emisora" in p or "country" in p or media_type == MediaType.RADIO):
        score = 85
    elif _BARE_104.search(p):
        score = 75
    else:
        return 0
    if media_type == MediaType.RADIO:
        score += 5
    return min(score, 100)


class Q104Skill(OVOSCommonPlaybackSkill):
    def __init__(self, *args, **kwargs):
        super().__init__(supported_media=[MediaType.RADIO, MediaType.MUSIC, MediaType.GENERIC],
                         skill_icon=join(dirname(__file__), "res", "q104.png"),
                         *args, **kwargs)

    def initialize(self):
        # Helps OCP's classifier treat these words as a radio station name.
        # Optional: needs ovos-classifiers, which this install does not have.
        try:
            self.register_ocp_keyword(MediaType.RADIO, "radio_station",
                                      ["Q104", "Q 104", "Cu ciento cuatro", "Q104 Kansas City"])
        except ImportError:
            LOG.debug("ovos-skill-q104: ovos-classifiers not installed, skipping OCP keywords")
        if not self.settings.get("stream_url"):
            LOG.warning("ovos-skill-q104: stream_url is not set in settings.json; the skill will not answer")

    @classproperty
    def runtime_requirements(self):
        return RuntimeRequirements(internet_before_load=False, network_before_load=True,
                                   gui_before_load=False, requires_internet=False,
                                   requires_network=True, requires_gui=False,
                                   no_internet_fallback=True, no_network_fallback=False,
                                   no_gui_fallback=True)

    @ocp_search()
    def search_q104(self, phrase: str, media_type: MediaType) -> Iterable[MediaEntry]:
        url = self.settings.get("stream_url")
        score = match_score(phrase, media_type)
        if not url or score < 60:
            return
        yield MediaEntry(media_type=MediaType.RADIO,
                         uri=url,
                         title=TITLE,
                         artist=ARTIST,
                         playback=PlaybackType.AUDIO,
                         image=IMAGE,
                         skill_id=self.skill_id,
                         match_confidence=score,
                         length=-1,  # live stream
                         skill_icon=self.skill_icon)
