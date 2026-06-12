set dotenv-load := true   # load .env into every recipe (OPENAI_API_KEY, PINECONE_API_KEY, ...)

function_url := `pulumi -C infra stack output function_url 2>/dev/null || echo "not deployed"`

# Package app code + prompts + dependencies into a zip for Lambda
package:
    #!/usr/bin/env bash
    rm -rf /tmp/lambda-pkg && mkdir /tmp/lambda-pkg
    uv pip install openai boto3 httpx pinecone --target /tmp/lambda-pkg --python-platform x86_64-manylinux_2_28 --python-version 3.12 --quiet
    cp -r app prompts /tmp/lambda-pkg/
    cd /tmp/lambda-pkg && zip -r {{justfile_directory()}}/app.zip . -x "**/__pycache__/*" "**/*.pyc" "**/*.dist-info/*" > /dev/null
    echo "app.zip built: $(du -sh {{justfile_directory()}}/app.zip | cut -f1)"

# Deploy to AWS
deploy: package
    cd infra && pulumi up

# Tear down all AWS resources
destroy:
    cd infra && pulumi destroy

# Backfill running history into Pinecone memory (run once after deploy)
backfill:
    #!/usr/bin/env bash
    export PINECONE_API_KEY=$(cd infra && pulumi config get pineconeApiKey)
    export PINECONE_INDEX_NAME=$(cd infra && pulumi stack output memory_index)
    uv run --with pinecone python scripts/backfill.py

# Trigger the 6am morning check-in path
invoke-cron:
    aws lambda invoke \
        --function-name momentum-app \
        --payload '{"source":"aws.scheduler"}' \
        --cli-binary-format raw-in-base64-out \
        /tmp/cron-out.json && cat /tmp/cron-out.json

# POST a canned Strava webhook payload to the FunctionURL
invoke-webhook:
    curl -s -X POST {{function_url}} \
        -H "Content-Type: application/json" \
        -d @test-fixtures/strava-webhook.json | jq .

# Tail Lambda logs
tail-logs:
    aws logs tail /aws/lambda/momentum-app --follow

# ---- Local CLI (run the coach inline, no AWS) — needs .env with OPENAI_API_KEY + PINECONE_API_KEY ----

local_index := "ai-running-coach-local"
run := "uv run --no-project --with openai --with pinecone --with typing_extensions --with httpx python"

# One-time: create a local Pinecone dev index and backfill running history into it
local-setup:
    PINECONE_INDEX_NAME={{local_index}} {{run}} scripts/ensure_index.py
    PINECONE_INDEX_NAME={{local_index}} {{run}} scripts/backfill.py

# The 6 AM check-in, printed to your terminal
morning *ARGS:
    PINECONE_INDEX_NAME={{local_index}} {{run}} -m app.cli morning {{ARGS}}

# Review your latest run (add --sample to skip Strava and use the fixture run)
review *ARGS:
    PINECONE_INDEX_NAME={{local_index}} {{run}} -m app.cli review {{ARGS}}

# Tear down the local dev index
local-destroy:
    PINECONE_INDEX_NAME={{local_index}} {{run}} -c "import os;from pinecone import Pinecone;Pinecone(api_key=os.environ['PINECONE_API_KEY']).delete_index(os.environ['PINECONE_INDEX_NAME']);print('deleted')"
