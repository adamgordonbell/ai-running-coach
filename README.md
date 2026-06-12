# AI Running Coach

Example code from the talk *I Built an AI Running Coach* (PyTexas 2026).

**This is a simplified version of my real Momentum running coach** 


> **Memory variant (this branch):** swaps the original S3 "append the whole file" memory for a **Pinecone** serverless index with integrated inference. `save_observation` upserts a note; each prompt retrieves only the *relevant* notes instead of dumping the entire context file. Pulumi provisions the index. See [Start here](#start-here-appllmpy).

## Simplifications vs. the real system

- **Memory:** production uses chat → DynamoDB journals → weekly summarizer → vector store. This demo keeps DynamoDB for structured runs and Pinecone for durable observations.
- **No fitness metrics:** real system computes CTL/ATL training load, availability %, and durability from Strava HR streams and injects them into every prompt. This demo omits that module.
- **No zone calculation:** real system computes HR zones from Strava streams. This demo uses avg HR only.
- **Strava webhook auth:** Strava provides no request signing — both systems rely on the GET handshake only

## Overview

Your data + LLM + feedback loop. Two triggers. One Lambda. ~$1/month.

```
6am every day      → EventBridge → Lambda → GPT-4o → Slack
After every run    → Strava webhook → Lambda → GPT-4o → Slack
Coach notices something → save_observation() → Pinecone upsert → recalled when relevant
```

## Architecture

```
EventBridge (6am) ──┐
                     ├──► Lambda ──► context.py  (DynamoDB: recent runs + MVW progress)
Strava webhook   ──┘         │
                             ├──► llm.py      (prompts/ + Pinecone recall + save_observation tool)
                             │       └──► memory.py  (Pinecone: remember / recall)
                             └──► slack.py    (post message)
```

## Start here: `app/llm.py`

Three things:
1. Load coach voice + training plan from disk, then **recall** the athlete history relevant to today's situation from Pinecone (`memory.recall`)
2. Call GPT-4o with one tool: `save_observation(text)`
3. If the model calls the tool, **upsert** the observation to Pinecone (`memory.remember`) and loop

`app/memory.py` is the whole memory mechanism: `remember()` embeds + upserts one note, `recall()` does top-k semantic retrieval. Integrated inference means we send raw text both ways — Pinecone embeds it, so there's no separate embedding pipeline.

**Backfill:** `scripts/backfill.py` loads `prompts/athlete_context.md` (one note per bullet) into the index — swap `BACKFILL_SOURCE` to point at your real running journal.

## Setup

You need: a Strava app, OpenAI key, Slack bot, and an AWS account.
Copy `.env.example` to `.env` for local dev. For deployment, set secrets via Pulumi:

```bash
cd infra && uv sync
pulumi config set --secret openaiApiKey   sk-...
pulumi config set --secret slackBotToken  xoxb-...
pulumi config set --secret pineconeApiKey pcsk_...   # free Pinecone Starter key
# (see .env.example for the full list)
```

### Run it locally (no AWS)

Run the coach inline in your terminal — the same two paths the Lambda runs, printed to stdout instead of Slack. Needs only `OPENAI_API_KEY` + `PINECONE_API_KEY` in `.env`:

```bash
cp .env.example .env      # fill in OPENAI_API_KEY + PINECONE_API_KEY
just local-setup          # create a local Pinecone index + backfill history
just morning              # the 6 AM check-in
just review --sample      # review the bundled fixture run
just review               # review your latest Strava run (if Strava creds set)
just morning --post       # also post to Slack
just local-destroy        # delete the local index when done
```

Recent runs come from `test-fixtures/recent-activities.json` locally (DynamoDB in the deployed Lambda); memory comes from Pinecone either way.

### Deploy

```bash
just deploy   # build zip + pulumi up (creates the Pinecone index too)
just backfill # load running history from athlete_context.md into Pinecone
just invoke-cron     # test the morning check-in
just invoke-webhook  # test post-run review
just destroy         # tear down when done
```
.
