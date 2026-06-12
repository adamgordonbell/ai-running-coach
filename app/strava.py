import httpx


def refresh_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    response = httpx.post(
        "https://www.strava.com/oauth/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    response.raise_for_status()
    return response.json()["access_token"]


def get_latest_activity_id(access_token: str) -> int:
    """Most recent activity id for the authed athlete — used by `review` with no id."""
    response = httpx.get(
        "https://www.strava.com/api/v3/athlete/activities",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"per_page": 1},
    )
    response.raise_for_status()
    items = response.json()
    if not items:
        raise RuntimeError("No Strava activities found for this athlete.")
    return items[0]["id"]


def get_activity(access_token: str, activity_id: int) -> dict:
    response = httpx.get(
        f"https://www.strava.com/api/v3/activities/{activity_id}",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    response.raise_for_status()
    raw = response.json()
    return {
        "id": raw["id"],
        "name": raw["name"],
        "type": raw["type"],
        "distance_km": round(raw["distance"] / 1000, 2),
        "duration_min": round(raw["moving_time"] / 60),
        "avg_hr": raw.get("average_heartrate"),
        "elevation_m": round(raw.get("total_elevation_gain", 0)),
        "start_date": raw["start_date_local"],
    }


# HR zone boundaries [low, high) in bpm — from Momentum's athlete profile
# (Z1 <120, Z2 120-142, Z3 143-158, Z4 159-167, Z5 168+; contiguous so no
# boundary samples are dropped). Strava's /zones endpoint is subscription-gated
# (402), so we compute from the raw HR stream like Momentum's CalculateHRZones.
HR_ZONES = [(0, 120), (120, 143), (143, 159), (159, 168), (168, 300)]


def get_activity_zones(access_token: str, activity_id: int) -> list[int] | None:
    """Minutes spent in each HR zone (Z1..Z5), computed from the HR stream.
    None if the activity has no heart-rate data."""
    response = httpx.get(
        f"https://www.strava.com/api/v3/activities/{activity_id}/streams",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"keys": "heartrate", "key_by_type": "true"},
    )
    if response.status_code != 200:
        return None
    hr = response.json().get("heartrate", {}).get("data", [])
    if not hr:
        return None
    seconds = [0] * len(HR_ZONES)
    for h in hr:  # 1 Hz stream → one sample ≈ one second
        for i, (lo, hi) in enumerate(HR_ZONES):
            if lo <= h < hi:
                seconds[i] += 1
                break
    return [round(s / 60) for s in seconds]
