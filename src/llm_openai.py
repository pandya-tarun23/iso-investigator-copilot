import os
from typing import Optional

from openai import OpenAI


def generate_analyst_note(prompt: str, model: Optional[str] = None) -> str:
    """
    Calls OpenAI Responses API and returns plain text.
    Requires OPENAI_API_KEY in environment variables.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set. Set it in your environment variables.")

    client = OpenAI(api_key=api_key)

    # Let user control model via env var; sensible default.
    # If this model isn't available on your account, set OPENAI_MODEL to one you have.
    model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    response = client.responses.create(
        model=model,
        input=prompt
    )

    # SDK provides output_text convenience
    return response.output_text
