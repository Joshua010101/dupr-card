import json
import os
from datetime import datetime, timezone
import requests

BASE_URL = "https://api.dupr.com"
RATING_FILE = "rating.json"


def fetch_profile() -> dict:
    cookie = os.getenv("DUPR_COOKIE", "").strip()
    if not cookie:
        raise RuntimeError("Missing DUPR_COOKIE secret.")

    headers = {
        "Cookie": cookie,
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }

    last_error = None
    for endpoint in ("/user/v1.0/profile/", "/user/v1.0/profile", "/public/user/info"):
        resp = requests.get(f"{BASE_URL}{endpoint}", headers=headers, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            return data.get("result", data)
        last_error = f"{endpoint} -> {resp.status_code}: {resp.text[:200]}"
        print(f"Attempt failed: {last_error}")

    raise RuntimeError(f"All profile endpoints failed. Last error: {last_error}")


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def extract_total_matches(profile: dict, stats: dict):
    """Try common DUPR fields for match count; return None if unavailable."""
    # 1. Direct total fields
    for source in (stats, profile):
        for key in ("totalMatches", "matchCount", "matchesCount", "gamesPlayed"):
            val = source.get(key)
            if isinstance(val, (int, float)) and val >= 0:
                return int(val)

    # 2. Sum wins + losses (overall or split by doubles/singles)
    total = 0
    found_any = False
    for source in (stats, profile):
        for key in ("wins", "losses", "doublesWins", "doublesLosses", "singlesWins", "singlesLosses"):
            val = source.get(key)
            if isinstance(val, (int, float)) and val >= 0:
                total += int(val)
                found_any = True
        if found_any:
            return total

    return None


def main() -> None:
    profile = fetch_profile()

    # Load existing rating.json so clubs, totalMatches, careerHigh, and verifyUrl are preserved
    old_data = {}
    if os.path.exists(RATING_FILE):
        with open(RATING_FILE, "r", encoding="utf-8") as f:
            old_data = json.load(f)

    stats = profile.get("stats") or {}
    print("DEBUG stats keys:", list(stats.keys()))
    print("DEBUG profile keys:", list(profile.keys()))

    doubles = str(stats.get("doubles") or profile.get("doubles") or "NR")
    singles = str(stats.get("singles") or profile.get("singles") or "NR")
    doubles_rel = str(stats.get("doublesReliabilityScore") or "N/A")
    singles_rel = str(stats.get("singlesReliabilityScore") or "N/A")

    name = profile.get("fullName") or profile.get("name") or old_data.get("name") or "Player"
    dupr_id = profile.get("duprId") or old_data.get("dupr_id") or ""

    # Preserve existing verifyUrl unless DUPR returns an id we can link to
    verify_url = old_data.get("verifyUrl") or "https://dashboard.dupr.com"
    if dupr_id and "dashboard.dupr.com/dashboard/player/" not in verify_url:
        verify_url = f"https://dashboard.dupr.com/dashboard/player/{dupr_id}"

    # Preserve careerHigh and auto-bump it if a new rating beats the old high
    career_high = old_data.get("careerHigh") or {"type": "doubles", "value": doubles}
    current_best = to_float(career_high.get("value")) or -1.0

    for rating_type, rating_val in (("doubles", doubles), ("singles", singles)):
        numeric = to_float(rating_val)
        if numeric is not None and numeric > current_best:
            current_best = numeric
            career_high = {"type": rating_type, "value": rating_val}

    # Auto-fetch totalMatches when available, otherwise keep existing value
    fetched_matches = extract_total_matches(profile, stats)
    total_matches = (
        fetched_matches
        if fetched_matches is not None
        else old_data.get("totalMatches", 0)
    )

    # Format like "Dec 21, 2026" to match index.html
    now = datetime.now(timezone.utc)
    last_updated = f"{now.strftime('%b')} {now.day}, {now.year}"

    new_data = {
        **old_data,
        "name": name,
        "dupr_id": dupr_id,
        "doubles": doubles,
        "doubles_reliability": doubles_rel,
        "singles": singles,
        "singles_reliability": singles_rel,
        "careerHigh": career_high,
        "totalMatches": total_matches,
        "verifyUrl": verify_url,
        "lastUpdated": last_updated,
        "clubs": old_data.get("clubs", []),
    }

    comparable_keys = [
        "name",
        "dupr_id",
        "doubles",
        "doubles_reliability",
        "singles",
        "singles_reliability",
        "careerHigh",
        "totalMatches",
        "verifyUrl",
    ]
    if old_data and all(old_data.get(k) == new_data.get(k) for k in comparable_keys):
        print("No rating change detected. Leaving rating.json untouched.")
        return

    with open(RATING_FILE, "w", encoding="utf-8") as f:
        json.dump(new_data, f, indent=2)
    print("Updated rating.json:", new_data)


if __name__ == "__main__":
    main()
