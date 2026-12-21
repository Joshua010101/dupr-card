import json
import os
from datetime import datetime, timezone
import requests

BASE_URL = "https://api.dupr.com"
RATING_FILE = "rating.json"


def get_headers() -> dict:
    cookie = os.getenv("DUPR_COOKIE", "").strip()
    if not cookie:
        raise RuntimeError("Missing DUPR_COOKIE secret.")
    return {
        "Cookie": cookie,
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }


def fetch_profile(headers: dict) -> dict:
    last_error = None
    for endpoint in ("/user/v1.0/profile/", "/user/v1.0/profile", "/public/user/info"):
        resp = requests.get(f"{BASE_URL}{endpoint}", headers=headers, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            return data.get("result", data)
        last_error = f"{endpoint} -> {resp.status_code}: {resp.text[:200]}"
        print(f"Attempt failed: {last_error}")

    raise RuntimeError(f"All profile endpoints failed. Last error: {last_error}")


def fetch_total_matches(headers: dict, player_id):
    """Fetch total matches from DUPR match history endpoints."""
    if not player_id:
        return None

    endpoints = [
        f"/player/v1.0/{player_id}/history?offset=0&limit=1",
        f"/player/v1.0/{player_id}/history",
        f"/match/v1.0/history?offset=0&limit=1",
    ]
    for endpoint in endpoints:
        try:
            resp = requests.get(f"{BASE_URL}{endpoint}", headers=headers, timeout=15)
            if resp.status_code == 200:
                payload = resp.json()
                result = payload.get("result", payload)
                if isinstance(result, dict):
                    for key in ("total", "totalElements", "totalCount", "count"):
                        val = result.get(key)
                        if isinstance(val, (int, float)) and val >= 0:
                            print(f"Fetched totalMatches={int(val)} from {endpoint}")
                            return int(val)
                    hits = result.get("hits")
                    if isinstance(hits, list):
                        print(f"Fetched totalMatches={len(hits)} (hits len) from {endpoint}")
                        return len(hits)
            else:
                print(f"History attempt failed: {endpoint} -> {resp.status_code}")
        except Exception as exc:
            print(f"History attempt error on {endpoint}: {exc}")

    return None


def fetch_clubs(headers: dict, player_id):
    """Fetch the user's DUPR clubs (name, count, logo)."""
    endpoints = [
        "/user/club/membership",
        "/club/v1.0/my-clubs",
    ]
    if player_id:
        endpoints.append(f"/player/v1.0/{player_id}/clubs")

    for endpoint in endpoints:
        try:
            resp = requests.get(f"{BASE_URL}{endpoint}", headers=headers, timeout=15)
            if resp.status_code != 200:
                print(f"Club attempt failed: {endpoint} -> {resp.status_code}")
                continue

            payload = resp.json()
            result = payload.get("result", payload)

            # Extract list of club entries from common response shapes
            raw_clubs = []
            if isinstance(result, list):
                raw_clubs = result
            elif isinstance(result, dict):
                raw_clubs = (
                    result.get("hits")
                    or result.get("clubs")
                    or result.get("content")
                    or result.get("items")
                    or []
                )

            if raw_clubs:
                print(f"DEBUG club sample from {endpoint}:", json.dumps(raw_clubs[0])[:500])

            clubs = []
            for item in raw_clubs:
                if not isinstance(item, dict):
                    continue
                club_obj = item.get("club") if isinstance(item.get("club"), dict) else item
                name = (
                    club_obj.get("clubName")
                    or club_obj.get("name")
                    or item.get("clubName")
                    or item.get("name")
                    or ""
                )
                if not name:
                    continue

                logo = (
                    club_obj.get("mediaUrl")
                    or club_obj.get("logoUrl")
                    or club_obj.get("imageUrl")
                    or club_obj.get("avatarUrl")
                    or item.get("mediaUrl")
                    or ""
                )
                count = (
                    club_obj.get("matchCount")
                    or club_obj.get("totalMatches")
                    or club_obj.get("memberCount")
                    or club_obj.get("totalMembers")
                    or item.get("matchCount")
                    or item.get("memberCount")
                    or 0
                )

                clubs.append({
                    "name": name,
                    "count": int(count) if isinstance(count, (int, float)) else 0,
                    "logo": logo,
                })

            print(f"Fetched {len(clubs)} clubs from {endpoint}")
            return clubs
        except Exception as exc:
            print(f"Club attempt error on {endpoint}: {exc}")

    return None


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def main() -> None:
    headers = get_headers()
    profile = fetch_profile(headers)

    old_data = {}
    if os.path.exists(RATING_FILE):
        with open(RATING_FILE, "r", encoding="utf-8") as f:
            old_data = json.load(f)

    stats = profile.get("stats") or {}
    doubles = str(stats.get("doubles") or profile.get("doubles") or "NR")
    singles = str(stats.get("singles") or profile.get("singles") or "NR")
    doubles_rel = str(stats.get("doublesReliabilityScore") or "N/A")
    singles_rel = str(stats.get("singlesReliabilityScore") or "N/A")

    name = profile.get("fullName") or profile.get("name") or old_data.get("name") or "Player"
    dupr_id = str(profile.get("id") or profile.get("duprId") or old_data.get("dupr_id") or "")

    verify_url = old_data.get("verifyUrl") or "https://dashboard.dupr.com"
    if dupr_id and "dashboard.dupr.com/dashboard/player/" not in verify_url:
        verify_url = f"https://dashboard.dupr.com/dashboard/player/{dupr_id}"

    career_high = old_data.get("careerHigh") or {"type": "doubles", "value": doubles}
    current_best = to_float(career_high.get("value")) or -1.0
    for rating_type, rating_val in (("doubles", doubles), ("singles", singles)):
        numeric = to_float(rating_val)
        if numeric is not None and numeric > current_best:
            current_best = numeric
            career_high = {"type": rating_type, "value": rating_val}

    fetched_matches = fetch_total_matches(headers, dupr_id)
    total_matches = (
        fetched_matches
        if fetched_matches is not None
        else old_data.get("totalMatches", 0)
    )

    fetched_clubs = fetch_clubs(headers, dupr_id)
    clubs = (
        fetched_clubs
        if fetched_clubs is not None
        else old_data.get("clubs", [])
    )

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
        "clubs": clubs,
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
        "clubs",
    ]
    if old_data and all(old_data.get(k) == new_data.get(k) for k in comparable_keys):
        print("No rating change detected. Leaving rating.json untouched.")
        return

    with open(RATING_FILE, "w", encoding="utf-8") as f:
        json.dump(new_data, f, indent=2)
    print("Updated rating.json:", new_data)


if __name__ == "__main__":
    main()
