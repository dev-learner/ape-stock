# grokit/tell_me_about_company.py
# NAME: Tell me about company
# DESC: Asks Grok for a structured business, quality, and risk briefing on a chosen company.
# DETAIL: Prompts for a company name or ticker in Tool 11, then asks Grok for a structured structural overview covering business model, competitive position, quality clues, and key risks—without relying on live web search or guessing stale prices. Makes no database changes.
# PROMPT: Enter company name or ticker (e.g. Kier Group PLC (KIE.L)):
# ALLOW_DELETE: 1
# RUN: Tool11

"""
Company Check
-------------
Prompts for a company name/ticker via Tool 11 (or CLI arg) and asks Grok for a
concise, structured business briefing without relying on live market data.
"""

import os
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows subprocess pipes so £ and — render cleanly
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Ensure project root is on the path so we can find .env
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    print("ERROR: python-dotenv is not installed.")
    print("Run: pip install python-dotenv")
    sys.exit(1)

try:
    from openai import OpenAI
except ImportError:
    print("ERROR: openai package is not installed.")
    print("Run: pip install openai")
    sys.exit(1)

SYSTEM_PROMPT = """You are a sharp equity research analyst giving a concise company briefing.
You do NOT have live web search or real-time market data.
Rules:
- Never guess or invent current share prices, market caps, valuation ratios, or recent news.
- Focus on durable business mechanics, industry structure, competitive edge, financial quality traits, and structural risks.
- Keep each section tight, concrete, and scannable (bullet points, no fluff).
- Use plain text / standard symbols cleanly."""


def main():
    api_key = os.getenv("XAI_API_KEY")
    base_url = os.getenv("XAI_BASE_URL", "https://api.x.ai/v1")
    model = os.getenv("DEFAULT_MODEL", "grok-4")

    if not api_key:
        print("ERROR: XAI_API_KEY not found in .env")
        return

    company = (
        os.getenv("GROKIT_ARG", "").strip()
        or (" ".join(sys.argv[1:]).strip() if len(sys.argv) > 1 else "")
    )
    if not company:
        print("ERROR: No company name or ticker provided.")
        return

    user_prompt = f"""Give me a structured company briefing on: {company}

Format your response with these exact sections:

1. Business Model & Revenue Drivers
- What they actually do, who their customers are, and how they make money.
- Primary listing / index context (without guessing current market cap or share price).

2. Competitive Position & Edge
- What gives them an advantage (scale, switching costs, contracts, regulation, brand) or why competition is tough.

3. Business Quality & Financial Clues
- Typical margin profile, cash conversion, capital intensity, and balance-sheet traits for this business.

4. Key Risks & Red Flags to Watch
- Structural headwinds, cyclicality, contract/debt risks, or common traps for investors in this name.

5. One-Line Verdict
- A single blunt sentence summing up what kind of business this is."""

    print(f"Target:      {company}")
    print(f"Using model: {model}")
    print(f"Endpoint:    {base_url}")
    print("Sending prompt...\n")

    try:
        client = OpenAI(api_key=api_key, base_url=base_url)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=1200,
            temperature=0.3
        )
        reply = response.choices[0].message.content.strip()
        print(reply)
    except Exception as e:
        print("ERROR: API call failed")
        print(str(e))


if __name__ == "__main__":
    main()
    