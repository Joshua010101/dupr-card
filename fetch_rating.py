import json
import os
from datetime import datetime, timezone
import requests

BASE_URL = "https://api.dupr.com"
RATING_FILE = "rating.json"


def get_access_token() -> str:
    refresh_token = os.getenv("DUPR_REFRESH_TOKEN", "").strip()
    if refresh_token:
        resp = requests.get(
            f"{BASE_URL}/auth/v1.0/refresh",
            headers={"Authorization": f"Bearer {refresh_token}"},
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            result = data.get("result", data)
            token = result.get("accessToken") or result.get("token")
            if token:
                return token
        print(f"Refresh token failed ({resp.status_code}), falling back to login...")

    email = os.getenv("DUPR_EMAIL", "").strip()
    password = os.getenv("DUPR_PASSWORD", "").strip()
    if not email or not password:
        raise RuntimeError("Missing DUPR_REFRESH_TOKEN or DUPR_EMAIL/DUPR_PASSWORD.")

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }

    resp = requests.post(
        f"{BASE_URL}/auth/v1.0/login",
        json={"email": email, "password": password},
        headers=headers,
        timeout=15,
    )
    if not resp.ok:
        print(f"Login failed ({resp.status_code}): {resp.text}")
        resp.raise_for_status()

    data = resp.json()
    result = data.get("result", data)
    token = result.get("accessToken") or result.get("token")
    if not token:
        raise RuntimeError(f"Could not find access token in login response: {data.keys()}")
    return token
    

def fetch_profile(token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    for endpoint in ("/user/v1.0/profile/", "/public/user/info"):
        resp = requests.get(f"{BASE_URL}{endpoint}", headers=headers, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            return data.get("result", data)
    resp.raise_for_status()
    return {}


def main() -> None:
    token = get_access_token()
    profile = fetch_profile(token)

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

    # Only overwrite if ratings or profile info actually changed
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
