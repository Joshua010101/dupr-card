import json
import os
from collections import Counter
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


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fetch_match_history_stats(headers: dict, player_id):
    """Fetch totalMatches, per-club match counts, and highest historical rating."""
    if not player_id:
        return None, {}, None

    all_matches = []
    offset = 0
    limit = 25
    total_reported = None

    while True:
        endpoint = f"/player/v1.0/{player_id}/history?offset={offset}&limit={limit}"
        try:
            resp = requests.get(f"{BASE_URL}{endpoint}", headers=headers, timeout=15)
            if resp.status_code != 200:
                print(f"History attempt failed: {endpoint} -> {resp.status_code}")
                break

            payload = resp.json()
            result = payload.get("result", payload)
            if not isinstance(result, dict):
                break

            if total_reported is None:
                for key in ("total", "totalElements", "totalCount", "count"):
                    val = result.get(key)
                    if isinstance(val, (int, float)) and val >= 0:
                        total_reported = int(val)
                        break

            hits = result.get("hits") or []
            if not isinstance(hits, list) or not hits:
                break

            all_matches.extend(hits)
            offset += len(hits)

            if total_reported is not None and offset >= total_reported:
                break
            if len(hits) < limit:
                break
        except Exception as exc:
            print(f"History attempt error on {endpoint}: {exc}")
            break

    if not all_matches and total_reported is None:
        return None, {}, None

    club_counts = Counter()
    best_type = None
    best_val = -1.0

    for match in all_matches:
        if not isinstance(match, dict):
            continue
        club_name = (match.get("clubName") or "").strip()
        if club_name:
            club_counts[club_name] += 1

        for team in (match.get("teams") or []):
            if not isinstance(team, dict):
                continue
            pre = team.get("preMatchRatingAndImpact") or {}
            for slot, suffix in (("player1", "1"), ("player2", "2")):
                player = team.get(slot) or {}
                if str(player.get("id")) != str(player_id):
                    continue

                post = player.get("postMatchRating") or {}
                candidates = [
                    ("doubles", post.get("doubles")),
                    ("singles", post.get("singles")),
                    ("doubles", pre.get(f"preMatchDoubleRatingPlayer{suffix}")),
                    ("singles", pre.get(f"preMatchSingleRatingPlayer{suffix}")),
                ]
                for r_type, r_val in candidates:
                    num = to_float(r_val)
                    if num is not None and num > best_val:
                        best_val = num
                        best_type = r_type

    history_high = (
        {"type": best_type, "value": f"{best_val:.3f}"}
        if best_type is not None
        else None
    )

    total_matches = total_reported if total_reported is not None else len(all_matches)
    print(
        f"Fetched totalMatches={total_matches}, club_counts={dict(club_counts)}, "
        f"history_high={history_high}"
    )
    return total_matches, dict(club_counts), history_high


def fetch_clubs(headers: dict, club_match_counts: dict):
    """Fetch clubs from /club/roles/v1.0/all and attach your personal match count per club."""
    endpoint = "/club/roles/v1.0/all"
    try:
        resp = requests.get(f"{BASE_URL}{endpoint}", headers=headers, timeout=15)
        if resp.status_code != 200:
            print(f"Club attempt failed: {endpoint} -> {resp.status_code}: {resp.text[:200]}")
            return None

        payload = resp.json()
        raw_clubs = payload.get("results") or payload.get("result") or []

        clubs = []
        for item in raw_clubs:
            if not isinstance(item, dict):
                continue
            name = (item.get("clubName") or item.get("name") or "").strip()
            if not name:
                continue

            logo = item.get("mediaUrl") or item.get("logoUrl") or ""
            played_here = club_match_counts.get(name, 0)

            clubs.append({
                "name": name,
                "count": int(played_here),
                "logo": logo,
            })

        print(f"Fetched {len(clubs)} club(s) from {endpoint}")
        return clubs
    except Exception as exc:
        print(f"Club attempt error on {endpoint}: {exc}")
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

    fetched_matches, club_match_counts, history_high = fetch_match_history_stats(headers, dupr_id)
    total_matches = (
        fetched_matches
        if fetched_matches is not None
        else old_data.get("totalMatches", 0)
    )

    career_high = old_data.get("careerHigh") or {"type": "doubles", "value": doubles}
    current_best = to_float(career_high.get("value")) or -1.0

    candidates = [("doubles", doubles), ("singles", singles)]
    if history_high:
        candidates.append((history_high["type"], history_high["value"]))

    for rating_type, rating_val in candidates:
        numeric = to_float(rating_val)
        if numeric is not None and numeric > current_best:
            current_best = numeric
            career_high = {"type": rating_type, "value": rating_val}

    fetched_clubs = fetch_clubs(headers, club_match_counts)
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
