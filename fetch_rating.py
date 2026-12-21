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


def main() -> None:
    profile = fetch_profile()

    stats = profile.get("stats") or {}
    doubles = stats.get("doubles") or profile.get("doubles") or "N/A"
    singles = stats.get("singles") or profile.get("singles") or "N/A"
    doubles_rel = stats.get("doublesReliabilityScore") or "N/A"
    singles_rel = stats.get("singlesReliabilityScore") or "N/A"

    new_data = {
        "name": profile.get("fullName") or profile.get("name") or "Player",
        "dupr_id": profile.get("duprId") or "",
        "doubles": str(doubles),
        "doubles_reliability": str(doubles_rel),
        "singles": str(singles),
        "singles_reliability": str(singles_rel),
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    if os.path.exists(RATING_FILE):
        with open(RATING_FILE, "r", encoding="utf-8") as f:
            old_data = json.load(f)
        comparable_keys = [
            "name",
            "dupr_id",
            "doubles",
            "doubles_reliability",
            "singles",
            "singles_reliability",
        ]
        if all(old_data.get(k) == new_data.get(k) for k in comparable_keys):
            print("No rating change detected. Leaving rating.json untouched.")
            return

    with open(RATING_FILE, "w", encoding="utf-8") as f:
        json.dump(new_data, f, indent=2)
    print("Updated rating.json:", new_data)


if __name__ == "__main__":
    main()
