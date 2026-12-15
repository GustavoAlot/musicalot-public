"""Explainable candidate ranking and user-selected automatic acceptance policy."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .files import Track

ALGORITHM = "v1"
MATCH_POLICY = "above-50-v1"
AUTO_ACCEPT_THRESHOLD = 0.50


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text))


def similarity(left, right):
    left, right = normalize(left), normalize(right)
    return SequenceMatcher(None, left, right).ratio() if left and right else 0.0


def versions(text):
    text = text.casefold()
    result = set()
    for key, pattern in {
        "live": r"(?:[\[(\-]\s*live\b|\blive\s+(?:at|from|in)\b|\blive\s*$)",
        "remix": r"\b(?:remix|rework|mix)\b", "remaster": r"\bremaster(?:ed)?\b",
        "cover": r"(?:[\[(]\s*cover\b|\bcover\s*(?:by\b|$)|\btribute\b|\bkaraoke\b)",
        "acoustic": r"\bacoustic\b", "sped": r"\b(?:sped|slowed|nightcore)\b",
        "instrumental": r"\binstrumental\b", "edit": r"\b(?:radio edit|extended)\b",
    }.items():
        if re.search(pattern, text):
            result.add(key)
    return result


def candidate(track: Track, item: dict) -> dict | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", str(item.get("videoId", ""))) or item.get("isAvailable") is False:
        return None
    title = str(item.get("title", ""))
    artists = [a.get("name", "") for a in item.get("artists", [])]
    album = (item.get("album") or {}).get("name")
    seconds = item.get("duration_seconds")
    if seconds is None and item.get("duration"):
        try:
            seconds = 0
            for part in item["duration"].split(":"):
                seconds = seconds * 60 + int(part)
        except ValueError:
            seconds = None
    title_score = similarity(track.title, title)
    artist_score = sum(max((similarity(a, b) for b in artists), default=0) for a in track.artists) / len(track.artists)
    scores = {"title": round(title_score, 4), "artists": round(artist_score, 4)}
    weighted = [(0.46, title_score), (0.30, artist_score)]
    if track.duration_ms and seconds:
        difference = abs(track.duration_ms / 1000 - seconds)
        duration_score = max(0, 1 - difference / max(12, track.duration_ms / 1000 * 0.12))
        scores["duration"] = round(duration_score, 4)
        scores["duration_delta_seconds"] = round(difference, 3)
        weighted.append((0.18, duration_score))
    if track.album and album:
        scores["album"] = round(similarity(track.album, album), 4)
        weighted.append((0.06, scores["album"]))
    confidence = sum(w * s for w, s in weighted) / sum(w for w, s in weighted)
    reasons = []
    official = item.get("videoType") == "MUSIC_VIDEO_TYPE_ATV"
    if official:
        confidence += 0.025
        reasons.append("Faixa de catálogo (Art Track); sinal de prioridade, não verificação independente.")
    mismatches = versions(track.title) ^ versions(title)
    for version in sorted(mismatches):
        confidence -= {"cover": 0.45, "remaster": 0.10, "edit": 0.12}.get(version, 0.30)
        reasons.append("Versão divergente: " + version)
    if track.isrc and item.get("isrc"):
        if normalize(track.isrc) == normalize(item["isrc"]):
            confidence = max(confidence, 0.98) if not mismatches else confidence
            reasons.append("ISRC idêntico.")
        else:
            confidence = min(confidence, 0.45)
            reasons.append("ISRC divergente.")
    if "duration" not in scores:
        confidence = min(confidence, 0.86)
        reasons.append("Duração não comparável.")
    if title_score < 0.80 or artist_score < 0.65:
        confidence = min(confidence, 0.69)
    return {"video_id": item["videoId"], "title": title, "artists": artists, "album": album,
            "duration_seconds": seconds, "official": official, "confidence": round(max(0, min(1, confidence)), 4),
            "scores": scores, "reasons": reasons}


def classify_candidates(candidates: list[dict]) -> dict:
    ranked = sorted(candidates, key=lambda c: c["confidence"], reverse=True)[:8]
    best = ranked[0] if ranked else None
    margin = best["confidence"] - ranked[1]["confidence"] if len(ranked) > 1 else 1
    status = "found" if best and best["confidence"] > AUTO_ACCEPT_THRESHOLD else "not_found"
    return {"status": status, "confidence": best["confidence"] if best else 0,
            "selected_video_id": best["video_id"] if status == "found" else None,
            "decision": "automatic" if status == "found" else None,
            "candidates": ranked, "margin": round(margin, 4)}


def match(track: Track, items: list[dict]) -> dict:
    by_id = {}
    for item in items:
        scored = candidate(track, item)
        if scored and (scored["video_id"] not in by_id or scored["confidence"] > by_id[scored["video_id"]]["confidence"]):
            by_id[scored["video_id"]] = scored
    return classify_candidates(list(by_id.values()))
