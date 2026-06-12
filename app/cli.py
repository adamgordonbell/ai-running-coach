"""Run the coach locally, inline — the same two paths the Lambda runs, but
printed to your terminal instead of posted to Slack.

    python -m app.cli morning            # the 6 AM check-in
    python -m app.cli review             # review your latest run
    python -m app.cli review --id 123    # review a specific Strava activity
    python -m app.cli review --sample    # review the bundled fixture run (no Strava)
    python -m app.cli morning --post     # also post to Slack

Recent runs come from DynamoDB when ACTIVITIES_TABLE is set (Lambda); otherwise
from test-fixtures/recent-activities.json. Memory comes from Pinecone either way.
Reads .env if present, so it runs with just OPENAI_API_KEY + PINECONE_* set.
"""
import argparse
import json
import os
from datetime import datetime, timezone, timedelta


def _load_dotenv(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _resolve_activity(activity_id: int | None, sample: bool) -> dict:
    """The just-completed run to review: explicit id > live latest > fixture.
    Live activities also get their HR zones attached under 'hr_zones'."""
    if not sample:
        cid = os.getenv("STRAVA_CLIENT_ID")
        if cid and (activity_id or os.getenv("STRAVA_REFRESH_TOKEN")):
            from app import strava
            token = strava.refresh_access_token(
                cid, os.environ["STRAVA_CLIENT_SECRET"], os.environ["STRAVA_REFRESH_TOKEN"]
            )
            aid = activity_id or strava.get_latest_activity_id(token)
            activity = strava.get_activity(token, aid)
            activity["hr_zones"] = strava.get_activity_zones(token, aid)
            return activity
    fixture = os.path.join(os.path.dirname(__file__), "..", "test-fixtures", "sample-activity.json")
    return json.load(open(fixture))


def cmd_morning() -> str:
    from app import context, coachformat, llm
    week_block = coachformat.format_week(context.get_recent_activities())
    today = datetime.now(timezone(timedelta(hours=-5))).strftime("%A, %B %d")
    prompt = f"Today is {today}. Write Adam's morning check-in.\n\n{context.build_context()}"
    return f"{week_block}\n\n{'─' * 60}\n\n{llm.chat(prompt)}"


def cmd_review(activity_id: int | None, sample: bool) -> str:
    from app import context, coachformat, llm
    activity = _resolve_activity(activity_id, sample)
    activity_block = coachformat.format_activity(activity)
    hr_note = f", avg HR {round(activity['avg_hr'])} bpm" if activity.get("avg_hr") else ""
    elev = f", {activity['elevation_m']}m climbing" if activity.get("elevation_m") else ""
    zones = activity.get("hr_zones")
    zone_note = ""
    if zones:
        zone_note = " HR zones (min): " + ", ".join(
            f"Z{i + 1} {m}" for i, m in enumerate(zones) if m > 0
        ) + "."
    prompt = (
        f"Adam just completed: {activity['name']} — "
        f"{activity['distance_km']} km, {activity['duration_min']} min{hr_note}{elev}.{zone_note} "
        f"Write his post-run coaching message now.\n\n"
        f"{context.build_context(activity)}"
    )
    return f"{activity_block}\n\n{'─' * 60}\n\n{llm.chat(prompt)}"


def main() -> None:
    parser = argparse.ArgumentParser(prog="coach", description="Run the AI running coach locally.")
    parser.add_argument("--post", action="store_true", help="also post the message to Slack")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("morning", help="generate the 6 AM check-in")
    pr = sub.add_parser("review", help="review the latest (or a given) run")
    pr.add_argument("--id", type=int, default=None, help="Strava activity id to review")
    pr.add_argument("--sample", action="store_true", help="use the bundled fixture run (no Strava)")
    args = parser.parse_args()

    _load_dotenv()

    if args.cmd == "morning":
        message = cmd_morning()
    else:
        message = cmd_review(args.id, args.sample)

    print(message)

    if args.post:
        from app import slack
        slack.post_message(
            os.environ["SLACK_BOT_TOKEN"], os.environ["SLACK_CHANNEL_ID"], message
        )
        print("\n[posted to Slack]")


if __name__ == "__main__":
    main()
