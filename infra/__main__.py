import json
import pulumi
import pulumi_aws as aws
import pulumi_pinecone as pinecone

config = pulumi.Config()
openai_key = config.require_secret("openaiApiKey")
slack_token = config.require_secret("slackBotToken")
slack_channel = config.require_secret("slackChannelId")
strava_client_id = config.require_secret("stravaClientId")
strava_client_secret = config.require_secret("stravaClientSecret")
strava_refresh_token = config.require_secret("stravaRefreshToken")
pinecone_api_key = config.require_secret("pineconeApiKey")
athlete_id = config.require("athleteId")

# Storage
activities_table = aws.dynamodb.Table(
    "activities",
    name="ai-running-coach-activities",
    billing_mode="PAY_PER_REQUEST",
    hash_key="athlete_id",
    range_key="start_date",
    attributes=[
        aws.dynamodb.TableAttributeArgs(name="athlete_id", type="S"),
        aws.dynamodb.TableAttributeArgs(name="start_date", type="S"),
    ],
)

# Long-term memory: Pinecone serverless index with integrated inference.
# `embed` attaches a hosted embedding model, so the app upserts/queries raw
# text and Pinecone does the embedding — no separate embedding pipeline.
# This is the "Pulumi provisions the memory as code" beat: the index that
# replaces the S3 context file is declared right here alongside the rest.
pinecone_provider = pinecone.Provider("pinecone", api_key=pinecone_api_key)

memory_index = pinecone.Index(
    "memory",
    name="ai-running-coach-memory",
    spec=pinecone.IndexSpecArgs(
        serverless=pinecone.IndexSpecServerlessArgs(cloud="aws", region="us-east-1"),
    ),
    embed=pinecone.IndexEmbedArgs(
        model="llama-text-embed-v2",
        field_map={"text": "text"},
    ),
    opts=pulumi.ResourceOptions(provider=pinecone_provider),
)

# IAM
lambda_role = aws.iam.Role(
    "lambda-role",
    assume_role_policy=json.dumps({
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}],
    }),
)
aws.iam.RolePolicyAttachment("lambda-logs", role=lambda_role.name,
    policy_arn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")
# Pinecone is reached over HTTPS with its own API key (in env), so the Lambda
# role only needs DynamoDB now — the S3 grant is gone with the context bucket.
aws.iam.RolePolicy("lambda-data", role=lambda_role.id, policy=activities_table.arn.apply(
    lambda arn: json.dumps({
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": ["dynamodb:PutItem", "dynamodb:Query"], "Resource": arn},
        ],
    })))

# Lambda
fn = aws.lambda_.Function(
    "app",
    name="momentum-app",
    runtime="python3.12",
    code=pulumi.FileArchive("../app.zip"),
    handler="app.handler.lambda_handler",
    role=lambda_role.arn,
    timeout=900,
    memory_size=512,
    environment=aws.lambda_.FunctionEnvironmentArgs(variables=pulumi.Output.all(
        memory_index.name, pinecone_api_key, openai_key, slack_token, slack_channel,
        strava_client_id, strava_client_secret, strava_refresh_token,
    ).apply(lambda v: {
        "PINECONE_INDEX_NAME": v[0], "PINECONE_API_KEY": v[1],
        "ACTIVITIES_TABLE": "ai-running-coach-activities",
        "ATHLETE_ID": athlete_id, "OPENAI_API_KEY": v[2],
        "SLACK_BOT_TOKEN": v[3], "SLACK_CHANNEL_ID": v[4],
        "STRAVA_CLIENT_ID": v[5], "STRAVA_CLIENT_SECRET": v[6],
        "STRAVA_REFRESH_TOKEN": v[7],
    })),
)

function_url = aws.lambda_.FunctionUrl("url",
    function_name=fn.name, authorization_type="NONE")

# EventBridge Scheduler — 6 AM ET daily
scheduler_role = aws.iam.Role(
    "scheduler-role",
    assume_role_policy=json.dumps({
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Principal": {"Service": "scheduler.amazonaws.com"}, "Action": "sts:AssumeRole"}],
    }),
)
aws.iam.RolePolicy("scheduler-invoke", role=scheduler_role.id,
    policy=fn.arn.apply(lambda arn: json.dumps({
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": "lambda:InvokeFunction", "Resource": arn}],
    })))

aws.scheduler.Schedule(
    "daily-checkin",
    schedule_expression="cron(0 6 * * ? *)",
    schedule_expression_timezone="America/New_York",
    flexible_time_window=aws.scheduler.ScheduleFlexibleTimeWindowArgs(mode="OFF"),
    target=aws.scheduler.ScheduleTargetArgs(
        arn=fn.arn,
        role_arn=scheduler_role.arn,
        input=json.dumps({"source": "aws.scheduler"}),
    ),
)

pulumi.export("function_url", function_url.function_url)
pulumi.export("memory_index", memory_index.name)
pulumi.export("memory_index_host", memory_index.host)
