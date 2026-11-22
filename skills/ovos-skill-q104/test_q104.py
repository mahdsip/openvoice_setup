"""Offline checks of the phrase matcher (run with the OVOS venv's python)."""
from ovos_utils.ocp import MediaType

from ovos_skill_q104 import match_score

YES = [
    "pon q104", "pon Q 104", "reproduce cu ciento cuatro", "pon la radio kiu 104",
    "pon q104 de kansas city", "pon la radio de kansas city", "quiero escuchar la emisora 104",
    "pon Q-104",
]
NO = [
    "pon somafm", "pon la radio", "pon rock fm", "pon la 1", "pon 104 canciones de queen",
    "pon kansas de los 70", "cuántos años tiene kansas city",
]

for p in YES:
    s = match_score(p, MediaType.RADIO)
    assert s >= 60, (p, s)
for p in NO:
    s = match_score(p, MediaType.GENERIC)
    assert s < 60, (p, s)
print(f"matcher OK: {len(YES)} positives, {len(NO)} negatives")
