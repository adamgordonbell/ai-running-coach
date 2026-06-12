import json
import os
from openai import OpenAI

from . import memory

PROMPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "prompts")

SAVE_OBSERVATION_TOOL = {
    "type": "function",
    "function": {
        "name": "save_observation",
        "description": "Save a durable observation about the athlete to long-term memory.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The observation to save."}
            },
            "required": ["text"],
        },
    },
}


def _load_system_prompt(situation: str) -> str:
    coach_voice = open(f"{PROMPTS_DIR}/coach_voice.md").read()
    training_plan = open(f"{PROMPTS_DIR}/training_plan.md").read()

    # Was: dump the entire athlete_context.md from S3 into every prompt.
    # Now: retrieve only the notes relevant to today's situation from Pinecone.
    notes = memory.recall(situation)
    athlete_context = "\n".join(f"- {n}" for n in notes) or "(no relevant history yet)"

    return "\n\n---\n\n".join([
        f"# Coach Voice\n{coach_voice}",
        f"# Training Plan\n{training_plan}",
        f"# Relevant Athlete History\n{athlete_context}",
    ])


def _save_observation(text: str) -> None:
    # Was: read-modify-write the whole S3 file. Now: one upsert into Pinecone.
    memory.remember(text)


def chat(activity_context: str) -> str:
    client = OpenAI()
    messages = [
        {"role": "system", "content": _load_system_prompt(activity_context)},
        {"role": "user", "content": activity_context},
    ]

    while True:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=messages,
            tools=[SAVE_OBSERVATION_TOOL],
        )
        msg = response.choices[0].message

        if msg.tool_calls:
            messages.append(msg)
            for call in msg.tool_calls:
                args = json.loads(call.function.arguments)
                _save_observation(args["text"])
                messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": "Saved.",
                })
        else:
            return msg.content
