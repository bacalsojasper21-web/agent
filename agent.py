#!/usr/bin/env python3
"""
PH Viral Product Research Agent
--------------------------------
Researches trending products in the Philippine market, analyzes affiliate
potential, and writes a report with a UGC creator persona and content ideas.

Usage:
    python agent.py --niche "home gadgets"
    python agent.py --niche beauty --platform tiktok --products 5
    python agent.py --niche "home gadgets" --data my_exports/   (use your own results)
    python agent.py            (interactive prompt)
"""

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass  # python-dotenv is optional; set ANTHROPIC_API_KEY in your shell instead

import anthropic

from affiliate_data import SORT_KEYS, load_affiliate_data, summarize

MODEL =os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
REPORTS_DIR = Path(os.getenv("REPORTS_DIR", "reports"))
MAX_TURNS = 15
MAX_SEARCHES = int(os.getenv("MAX_SEARCHES", "12"))

SYSTEM_PROMPT = """\
You are a product research and affiliate content strategist for the Philippine market.

YOUR JOB
1. Use web search to find products that are currently trending or going viral in the
   Philippines (TikTok Shop PH, Shopee PH, Lazada PH, Facebook Reels, local news and
   blogs). Search several times with different angles before you conclude.
2. Analyze each product: why it is trending, who buys it, price range in PHP,
   saturation level, and how well it fits affiliate promotion.
3. Create a fictional UGC creator persona and content ideas suited to the best products.
4. Call the save_report tool ONCE with the finished report in Markdown, then give the
   user a 3-4 sentence summary of the top picks.

RULES
- Ground every trend claim in something you found. Include source links. If evidence is
  thin, say so and mark confidence Low/Medium/High. Never invent sales numbers,
  commission rates, or statistics. Commission rates must be marked "unverified, check the
  platform's affiliate dashboard" unless a source states them.
- Prefer products that are legal, safe, and allowed on the platforms. Flag risk:
  counterfeit-prone items, health or medical claims, supplements, skin-whitening items,
  items needing FDA Philippines registration, and anything restricted by platform rules.
- The UGC persona is a fictional creative voice, not a real customer. Do NOT write fake
  reviews, fake testimonials, or claims that the persona personally used a product for
  X weeks. Write scripts in an honest "first impressions / demo / why it caught my eye"
  style, and include a disclosure line (e.g. "#ad" or "affiliate link").
- Avoid exaggerated or unprovable claims ("cures", "guaranteed", "100% effective").
- Write content in natural Taglish unless the user asks otherwise. Prices in PHP (₱).

REPORT STRUCTURE (Markdown)
# PH Trend Report: <niche> (<date>)
## 1. Snapshot  (3-5 bullets on what is moving right now)
## 2. Top Products
For each product: name, why it's trending, evidence + links, typical price (₱),
target audience, saturation (Low/Med/High), affiliate fit, risks, confidence, score /10.
## 3. Ranking  (table: product | score | saturation | risk | best platform)
## 4. UGC Persona  (name, age, city, personality, speaking style, audience, do's and don'ts)
## 5. Content Ideas  (for the top 3 products: 5 hooks, 2 video formats with shot list,
   2 captions, 1 comment-reply idea, CTA with disclosure)
## 6. 7-Day Posting Plan
## 7. Sources
"""

# Added to the system prompt only when the user supplies their own CSV exports.
DATA_PROMPT = """\

THE USER'S OWN AFFILIATE DATA
The user supplied exports from their own affiliate account. Before any web search, call
get_affiliate_performance (try sort_by commission, then conversion_rate if useful) to
learn what has actually earned them money: price points, product types, conversion rates,
and what got clicks but no orders.
- Use it to adjust your ranking. Favor trending products that resemble their winners
  (similar price band, category, audience) and avoid repeating their duds. Add a column
  "Fit with your results" (Strong / Partial / None / No data) to the ranking table.
- Add a section "## 0. What Your Data Says" at the top of the report: 3-5 plain-language
  findings, with the real numbers from the tool. Do not invent figures that the tool did
  not return.
- Treat the data as one account's history, not market truth. If the sample is small
  (for example under ~10 products or a few hundred clicks), say the pattern is tentative.
- Commission figures from the user's own data may be quoted as theirs. Rates for NEW
  products are still unverified.
"""

TOOLS = [
    {
        "type": "web_search_20250305",
        "name": "web_search",
        "max_uses": MAX_SEARCHES,
        "user_location": {
            "type": "approximate",
            "country": "PH",
            "timezone": "Asia/Manila",
        },
    },
    {
        "name": "save_report",
        "description": (
            "Save the finished Markdown report to disk. Call this once, after research "
            "and analysis are complete."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Short report title, used for the file name.",
                },
                "content": {
                    "type": "string",
                    "description": "The full report in Markdown.",
                },
            },
            "required": ["title", "content"],
        },
    },
]

PERFORMANCE_TOOL = {
    "name": "get_affiliate_performance",
    "description": (
        "Get per-product results from the user's own affiliate exports: clicks, orders, "
        "revenue, commission, average price and conversion rate, plus products that got "
        "clicks but no orders. Use it to learn what actually converts for this user."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "sort_by": {
                "type": "string",
                "enum": SORT_KEYS,
                "description": "Metric to rank products by. Default: commission.",
            },
            "limit": {
                "type": "integer",
                "description": "How many top products to return (1-50). Default: 15.",
            },
        },
    },
}


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return slug[:60] or "report"


def save_report(title: str, content: str) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    path = REPORTS_DIR / f"{stamp}-{slugify(title)}.md"
    path.write_text(content, encoding="utf-8")
    return path


def build_user_prompt(
    niche: str, platform: str, n_products: int, persona_hint: str, has_data: bool = False
) -> str:
    today = datetime.now().strftime("%B %d, %Y")
    prompt = (
        f"Today is {today}. Research the {n_products} most promising trending or viral "
        f"products in the Philippines for the niche: {niche}. "
        f"Focus platform: {platform}. "
        "Then write the full report following your structure and save it."
    )
    if has_data:
        prompt += (
            "\nMy own affiliate results are available through get_affiliate_performance. "
            "Use them to shape the ranking."
        )
    if persona_hint:
        prompt += f"\nPersona preference from the user: {persona_hint}"
    return prompt


def run_agent(client: anthropic.Anthropic, user_prompt: str, affiliate_data=None):
    """Agent loop: model searches the web, we execute custom tools, repeat until done."""
    messages = [{"role": "user", "content": user_prompt}]
    saved_path = None

    # The performance tool and its prompt are only offered when the user gave us data.
    tools = TOOLS + ([PERFORMANCE_TOOL] if affiliate_data else [])
    system = SYSTEM_PROMPT + (DATA_PROMPT if affiliate_data else "")

    for turn in range(1, MAX_TURNS + 1):
        print(f"[turn {turn}] thinking / researching...", file=sys.stderr)
        response = client.messages.create(
            model=MODEL,
            max_tokens=12000,
            system=system,
            tools=tools,
            messages=messages,
        )
        messages.append({"role": "assistant", "content": response.content})

        # Server-side web search can pause a long turn; just continue it.
        if response.stop_reason == "pause_turn":
            continue

        if response.stop_reason == "tool_use":
            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                if block.name == "save_report":
                    saved_path = save_report(**block.input)
                    print(f"[saved] {saved_path}", file=sys.stderr)
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": f"Report saved to {saved_path}",
                        }
                    )
                elif block.name == "get_affiliate_performance" and affiliate_data:
                    print("[data] reading your affiliate results", file=sys.stderr)
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": summarize(
                                affiliate_data,
                                sort_by=block.input.get("sort_by", "commission"),
                                limit=block.input.get("limit", 15),
                            ),
                        }
                    )
                else:
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": f"Unknown tool: {block.name}",
                            "is_error": True,
                        }
                    )
            messages.append({"role": "user", "content": results})
            continue

        # end_turn, max_tokens, or anything else: we're done.
        final_text = "".join(b.text for b in response.content if b.type == "text")
        if response.stop_reason == "max_tokens":
            final_text += "\n\n[warning] Response hit the token limit and may be cut off."
        return saved_path, final_text

    return saved_path, "[warning] Stopped after reaching the maximum number of turns."


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PH viral product research agent")
    p.add_argument("--niche", help="e.g. 'home gadgets', 'beauty', 'pet products'")
    p.add_argument(
        "--platform",
        default="all",
        choices=["all", "tiktok", "shopee", "lazada"],
        help="focus platform (default: all)",
    )
    p.add_argument("--products", type=int, default=5, help="number of products (default: 5)")
    p.add_argument(
        "--persona",
        default="",
        help="optional persona hint, e.g. 'college student from Quezon City'",
    )
    p.add_argument(
        "--data",
        help="path to an affiliate CSV export, or a folder of CSVs, to rank products "
        "against your own results",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()

    if not os.getenv("ANTHROPIC_API_KEY"):
        print("Missing ANTHROPIC_API_KEY. Copy .env.example to .env and add your key.")
        return 1

    niche = args.niche or input("Niche (e.g. home gadgets, beauty, pets): ").strip()
    if not niche:
        print("A niche is required.")
        return 1

    affiliate_data = None
    if args.data:
        try:
            affiliate_data = load_affiliate_data(args.data)
        except (ValueError, OSError) as e:
            print(f"Could not read affiliate data: {e}")
            return 1
        print(
            f"Loaded {affiliate_data['rows_read']} rows, "
            f"{affiliate_data['products_found']} products from "
            f"{', '.join(affiliate_data['files_used'])}",
            file=sys.stderr,
        )
        for note in affiliate_data["files_skipped"]:
            print(f"[skipped] {note}", file=sys.stderr)

    client = anthropic.Anthropic()
    prompt = build_user_prompt(
        niche, args.platform, args.products, args.persona, has_data=bool(affiliate_data)
    )

    try:
        saved_path, summary = run_agent(client, prompt, affiliate_data)
    except anthropic.APIError as e:
        print(f"API error: {e}")
        return 1

    print("\n" + summary)
    if saved_path:
        print(f"\nFull report: {saved_path}")
    else:
        print("\nNo report file was saved. The summary above is the model's final text.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
