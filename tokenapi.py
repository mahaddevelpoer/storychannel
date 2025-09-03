# tokenapi.py
import os
from openai import OpenAI

# GitHub ya OpenAI API Key
GITHUB_TOKEN = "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"

# GitHub Models endpoint
endpoint = "https://models.github.ai/inference"
model = "openai/gpt-4.1"   # Agar gpt-5 supported hai to change kar do

# Client
client = OpenAI(
    base_url=endpoint,
    api_key=GITHUB_TOKEN,
)

def generate_story():
    """Roman Urdu horror + comedy story generate karega."""
    prompt = "Ek 4 minute ki horror kahani likho jo thodi funny bhi ho, simple Roman Urdu language mein."

    try:
        response = client.chat.completions.create(
            messages=[
                {"role": "system", "content": "You are a horror storyteller."},
                {"role": "user", "content": prompt},
            ],
            model=model,
            temperature=0.8,
            max_tokens=400,
        )

        if response.choices and response.choices[0].message:
            return response.choices[0].message.content.strip()
        else:
            return None
    except Exception as e:
        print(f"❌ Error: {e}")
        return None
