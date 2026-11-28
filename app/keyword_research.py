
import json
import os
import re

import requests


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def generate_keyword_ideas(seed_keyword, website_url=None):
    api_key = os.getenv("OPENROUTER_API_KEY")
    model = os.getenv(
        "OPENROUTER_MODEL",
        "cohere/north-mini-code:free"
    )

    if not api_key:
        return {
            "status": "error",
            "message": "OpenRouter API key is not configured."
        }

    seed_keyword = (seed_keyword or "").strip()

    if not seed_keyword:
        return {
            "status": "error",
            "message": "A seed keyword is required."
        }

    if len(seed_keyword) > 255:
        return {
            "status": "error",
            "message": "Keyword must be 255 characters or fewer."
        }

    website_context = (
        f"Website URL: {website_url}"
        if website_url else "No website URL provided."
    )

    prompt = f"""
You are an SEO keyword research assistant.

Generate 10 relevant keyword ideas based on the information below.

Seed keyword: {seed_keyword}
{website_context}

For every keyword provide:
- keyword
- search_intent (Informational, Navigational, Commercial, or Transactional)

Return ONLY valid JSON in this exact structure:

{{
  "keywords": [
    {{
      "keyword": "example keyword",
      "search_intent": "Informational"
    }}
  ]
}}

Do not invent search volume or keyword difficulty.
Do not include markdown or explanations.
"""

    try:
        response = requests.post(
            OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": model,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "max_tokens": 1400
            },
            timeout=90
        )

        if response.status_code != 200:
            return {
                "status": "error",
                "message": (
                    f"AI provider returned HTTP "
                    f"{response.status_code}."
                )
            }

        data = response.json()
        choices = data.get("choices", [])

        if not choices:
            return {
                "status": "error",
                "message": "AI provider returned an empty response."
            }

        content = choices[0].get("message", {}).get("content")

        if not isinstance(content, str) or not content.strip():
            return {
                "status": "error",
                "message": "AI returned no usable text response."
            }

        content = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            content.strip(),
            flags=re.IGNORECASE
        )

        result = json.loads(content)
        keywords = result.get("keywords", [])

        valid_intents = {
            "Informational",
            "Navigational",
            "Commercial",
            "Transactional"
        }

        cleaned_keywords = []
        seen = set()

        for item in keywords:
            keyword = str(item.get("keyword", "")).strip()
            intent = str(
                item.get("search_intent", "")
            ).strip().title()

            if not keyword or len(keyword) > 255:
                continue

            if keyword.lower() in seen:
                continue

            if intent not in valid_intents:
                intent = "Informational"

            seen.add(keyword.lower())

            cleaned_keywords.append({
                "keyword": keyword,
                "search_intent": intent
            })

        return {
            "status": "success",
            "keywords": cleaned_keywords
        }

    except requests.Timeout:
        return {
            "status": "error",
            "message": "AI request timed out. Please try again."
        }

    except requests.RequestException:
        return {
            "status": "error",
            "message": "Could not connect to the AI provider."
        }

    except (ValueError, TypeError, AttributeError):
        return {
            "status": "error",
            "message": "AI returned an invalid response format."
        }
