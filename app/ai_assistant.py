
import os
import requests


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def call_openrouter(messages, temperature=0.5, max_tokens=1500):
    api_key = os.getenv("OPENROUTER_API_KEY")
    model = os.getenv("OPENROUTER_MODEL", "cohere/north-mini-code:free")

    if not api_key:
        return {
            "status": "error",
            "message": "OpenRouter API key is not configured."
        }

    try:
        response = requests.post(
            OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://seoautomation.local",
                "X-Title": "SEOAutomation"
            },
            json={
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens
            },
            timeout=60
        )

        if response.status_code != 200:
            return {
                "status": "error",
                "message": f"AI provider returned an error (HTTP {response.status_code}). Please try again later."
            }

        result = response.json()
        choices = result.get("choices", [])

        if not choices:
            return {
                "status": "error",
                "message": "The AI provider returned an empty response."
            }

        answer = choices[0].get("message", {}).get("content")

        if not answer or not answer.strip():
            return {
                "status": "error",
                "message": "The AI could not generate an answer."
            }

        return {
            "status": "success",
            "answer": answer.strip()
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

    except (ValueError, KeyError, TypeError):
        return {
            "status": "error",
            "message": "Could not process the AI response."
        }


def ask_seo_assistant(message, website_url=None):
    message = (message or "").strip()

    if not message:
        return {
            "status": "error",
            "message": "Please enter your SEO question."
        }

    if len(message) > 5000:
        return {
            "status": "error",
            "message": "Your message is too long. Maximum 5000 characters."
        }

    website_context = ""

    if website_url:
        website_context = f"\nWebsite URL: {website_url}"

    system_prompt = """
You are an expert SEO Assistant inside SEOAutomation.

Your responsibilities:
- Answer SEO-related questions.
- Explain technical SEO in simple language.
- Recommend on-page and off-page SEO improvements.
- Help with keyword research and search intent.
- Suggest SEO-friendly meta titles and descriptions.
- Recommend content optimization strategies.
- Explain website performance and indexing issues.

Rules:
- Give accurate and useful answers.
- Never invent search volume, keyword difficulty, rankings, or analytics data.
- Clearly mention when real SEO data is required.
- Use headings and bullet points where helpful.
- Keep answers professional and easy to understand.
"""

    return call_openrouter([
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": message + website_context}
    ])


def generate_social_content(topic, platforms, website_url=None):
    topic = (topic or "").strip()

    if not topic:
        return {
            "status": "error",
            "message": "Please enter a topic for your social media post."
        }

    if len(topic) > 1000:
        return {
            "status": "error",
            "message": "Topic is too long. Maximum 1000 characters."
        }

    allowed_platforms = {
        "wordpress",
        "facebook",
        "instagram",
        "linkedin",
        "pinterest",
        "x",
        "tiktok",
        "youtube",
        "threads"
    }

    if not isinstance(platforms, list):
        return {
            "status": "error",
            "message": "Please select at least one platform."
        }

    selected = [
        str(platform).lower().strip()
        for platform in platforms
        if str(platform).lower().strip() in allowed_platforms
    ]

    if not selected:
        return {
            "status": "error",
            "message": "Please select at least one supported platform."
        }

    platform_text = ", ".join(selected)
    website_context = f"\nWebsite URL: {website_url}" if website_url else ""

    system_prompt = """
You are a professional social media content strategist inside SEOAutomation.

Create engaging, original, platform-appropriate social media content.

Requirements:
- Write useful, natural and engaging content.
- Adapt tone and formatting to the selected platforms.
- Include relevant hashtags where appropriate.
- Avoid fake facts, fake statistics and unsupported claims.
- Do not claim that content has been published.
- Return only the generated post content, without explaining your process.
"""

    user_prompt = f"""
Create social media content about this topic:

{topic}

Selected platforms: {platform_text}
{website_context}

Write one adaptable post that can be used on the selected platforms.
"""

    return call_openrouter([
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}
    ], temperature=0.7, max_tokens=1200)
def optimize_content(content, target_keyword=None, website_url=None):
    content = (content or "").strip()
    target_keyword = (target_keyword or "").strip()
    website_url = (website_url or "").strip()

    if not content:
        return {
            "status": "error",
            "message": "Please enter the content you want to optimize."
        }

    if len(content) > 10000:
        return {
            "status": "error",
            "message": "Content is too long. Maximum 10,000 characters."
        }

    if len(target_keyword) > 200:
        return {
            "status": "error",
            "message": "Target keyword is too long. Maximum 200 characters."
        }

    system_prompt = """
You are a professional SEO content optimization specialist inside SEOAutomation.

Analyze and improve the user's supplied content.

Provide these sections:
1. SEO Content Analysis
2. Suggested SEO Title
3. Suggested Meta Description
4. Recommended Target Keyword
5. Recommended Headings (H1, H2 and H3)
6. Optimized Content
7. Internal Linking Suggestions
8. Final SEO Recommendations

Rules:
- Preserve the original meaning and important facts.
- Use the target keyword naturally without keyword stuffing.
- Improve readability, structure, clarity and search intent alignment.
- Do not invent facts, statistics, backlinks, search volume or ranking data.
- Do not claim that changes have been applied to the user's website.
- If information is missing, clearly say so.
- Keep the output professional and practical.
"""

    user_prompt = f"""
Please optimize the following content:

TARGET KEYWORD:
{target_keyword or "Not provided"}

WEBSITE URL:
{website_url or "Not provided"}

CONTENT:
{content}
"""

    return call_openrouter([
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}
    ], temperature=0.4, max_tokens=2500)