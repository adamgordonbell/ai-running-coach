"""Render the Momentum-style data blocks that print alongside the coach message:
an activity summary (post-run) and a weekly progress view (morning).

Pure formatting over data context.py already gathers — no I/O. EF / GAP / training
load stay simplified out (see README); we show what Strava gives directly.
"""
from datetime import datetime, timezone, timedelta

AEROBIC_TYPES = {"Run", "Hike", "TrailRun"}
STRENGTH_TYPES = {"WeightTraining", "Workout"}
WEEKLY_AEROBIC_TARGET_H = 5.0
LONG_RUN_MIN = 80  # matches context._mvw_progress


def _pace(distance_km: float, duration_min: int) -> str:
    if not distance_km:
        return "—"
    sec = duration_min * 60 / distance_km
    return f"{int(sec // 60)}:{int(sec % 60):02d} min/km"


def format_activity(a: dict, zones: list[int] | None = None) -> str:
    tag = " [LONG RUN]" if a.get("duration_min", 0) >= LONG_RUN_MIN else ""
    elev = f" · Elevation: {a['elevation_m']}m" if a.get("elevation_m") else ""
    hr = f" · Avg HR: {round(a['avg_hr'])} bpm" if a.get("avg_hr") else ""
    lines = [
        f"Latest Activity: {a['name']}",
        "",
        f"{a['name']}{tag}",
        f"Distance: {a['distance_km']} km · Duration: {a['duration_min']} min "
        f"· Pace: {_pace(a['distance_km'], a['duration_min'])}{elev}{hr}",
    ]
    z = zones if zones is not None else a.get("hr_zones")
    if z:
        parts = [f"Z{i + 1} {m}min" for i, m in enumerate(z) if m > 0]
        if parts:
            lines.append("HR Zones: " + " · ".join(parts))
    return "\n".join(lines)


def format_week(activities: list[dict], now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)

    by_day: dict[int, list[dict]] = {}
    aerobic_min = runs = 0
    long_run = strength = False
    for a in activities:
        try:
            d = datetime.strptime(str(a.get("start_date", ""))[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if d < week_start:
            continue
        by_day.setdefault((d - week_start).days, []).append(a)
        typ = str(a.get("type", ""))
        dur = int(a.get("duration_min", 0))
        if typ in AEROBIC_TYPES:
            aerobic_min += dur
            runs += 1
            if dur >= LONG_RUN_MIN:
                long_run = True
        if typ in STRENGTH_TYPES:
            strength = True

    target_min = WEEKLY_AEROBIC_TARGET_H * 60
    filled = min(16, round(aerobic_min / target_min * 16)) if target_min else 0
    bar = "█" * filled + "░" * (16 - filled)
    week_end = week_start + timedelta(days=6)
    out = [
        f"Week of {week_start.strftime('%b %-d')}-{week_end.strftime('%-d')}",
        "",
        f"Aerobic: {bar} {aerobic_min // 60}:{aerobic_min % 60:02d}h / {int(WEEKLY_AEROBIC_TARGET_H)}:00h",
    ]
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for i, label in enumerate(days):
        branch = "└─" if i == 6 else "├─"
        acts = by_day.get(i, [])
        if acts:
            desc = " + ".join(f"{int(x.get('duration_min', 0))}min {x.get('type', 'Activity')}" for x in acts)
            out.append(f"{branch} ✓ {label} - {desc}")
        else:
            out.append(f"{branch} ─ {label}")

    mvw_runs = "✓" * min(runs, 3) + "○" * max(0, 3 - runs)
    out += [
        "",
        f"MVW: {runs} runs {mvw_runs}  │  Long Run {'✓' if long_run else '○'}  │  Strength {'✓' if strength else '○'}",
    ]
    return "\n".join(out)
