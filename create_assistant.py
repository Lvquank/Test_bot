"""
create_assistant.py – One-time script to create the OptiBot assistant via API.

Run this once to get your OPENAI_ASSISTANT_ID, then add it to your .env file.
Usage:
    python create_assistant.py
"""

import os
import json
from openai import OpenAI

SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""


def main():
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise EnvironmentError("Set OPENAI_ASSISTANT_ID in your .env first.")

    client = OpenAI(api_key=api_key)

    assistant = client.beta.assistants.create(
        name="OptiBot",
        instructions=SYSTEM_PROMPT,
        model="gpt-4o",
        tools=[{"type": "file_search"}],
    )

    print(f"\n✅ Assistant created!")
    print(f"   Name : {assistant.name}")
    print(f"   ID   : {assistant.id}")
    print(f"\nAdd this to your .env file:")
    print(f"   OPENAI_ASSISTANT_ID={assistant.id}")

    # Save to a local file for convenience
    with open("assistant_info.json", "w") as f:
        json.dump({"assistant_id": assistant.id, "name": assistant.name}, f, indent=2)

    return assistant.id


if __name__ == "__main__":
    main()
