#!/usr/bin/env python3
"""Claude model router: picks a model, trims the prompt, tracks cost, enforces a daily limit.

Practice mode (free, default):  python router.py "Translate hello into Hindi"
Real call (paid API):           python router.py --live "Translate hello into Hindi"
Usage report:                   python router.py --report
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

# USD per million tokens (input, output). Checked December 2026; verify before relying on it.
MODELS = {
    "haiku":  {"id": "claude-haiku-5-5",  "price": (0.10, 0.50), "max_tokens": 1024},
    "sonnet": {"id": "claude-sonnet-5-6", "price": (2.00, 10.00), "max_tokens": 4096},
    "opus":   {"id": "claude-opus-5-6",   "price": (4.00, 20.00), "max_tokens": 8000},
}

# Edit these word lists to match your own work.
HARD = r"architect\w*|design a system|debug|root cause|refactor|security|prove|optimi[sz]e|trade-?offs?"
MEDIUM = r"code|function|script|explain|analy[sz]e|compare|write|essay|report|plan|review|error|bug"

LOG = Path(os.environ.get("ROUTER_LOG", Path(__file__).with_name("usage.jsonl")))
DAILY_LIMIT = float(os.environ.get("ROUTER_DAILY_LIMIT", "0.50"))


def choose_model(prompt):
    """Simple rules, so choosing costs no tokens."""
    text = prompt.lower()
    if re.search(rf"\b({HARD})\b", text) or len(text) > 20000:
        return "opus", "complex task or very long input"
    if re.search(rf"\b({MEDIUM})\b", text) or len(text) > 2000:
        return "sonnet", "coding, writing or analysis"
    return "haiku", "short, simple task"


def shorten(prompt):
    """Remove only wasted whitespace. Indentation and wording stay as they are."""
    text = "\n".join(line.rstrip() for line in prompt.splitlines())
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def estimate_tokens(text):
    """Rough and deliberately on the high side."""
    return len(text.encode("utf-8")) // 3 + 10


def cost(name, tokens_in, tokens_out):
    price_in, price_out = MODELS[name]["price"]
    if name == "haiku" and tokens_in > 100_000:  # Haiku costs more for long prompts
        price_in, price_out = 0.50, 2.50
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def read_log():
    if not LOG.exists():
        return []
    return [json.loads(line) for line in LOG.read_text().splitlines() if line.strip()]


def spent_today():
    today = dt.date.today().isoformat()
    return sum(r["cost"] for r in read_log() if r["date"] == today)


def report():
    totals = {}
    for r in read_log():
        t = totals.setdefault(r["model"], [0, 0, 0, 0.0])
        t[0] += 1
        t[1] += r["in"]
        t[2] += r["out"]
        t[3] += r["cost"]
    if not totals:
        print("No paid calls logged yet.")
        return
    print(f"{'model':8}{'calls':>7}{'input':>10}{'output':>10}{'cost $':>12}")
    for name, (calls, tin, tout, usd) in totals.items():
        print(f"{name:8}{calls:>7}{tin:>10}{tout:>10}{usd:>12.6f}")
    print(f"Today: ${spent_today():.6f} of ${DAILY_LIMIT:.2f} limit")


def main():
    p = argparse.ArgumentParser(description="Claude model router")
    p.add_argument("prompt", nargs="?", help="your request")
    p.add_argument("--file", help="attach a text file to the prompt")
    p.add_argument("--model", choices=MODELS, help="override the automatic choice")
    p.add_argument("--live", action="store_true", help="call the paid API")
    p.add_argument("--report", action="store_true", help="show usage so far")
    args = p.parse_args()

    if args.report:
        return report()
    if not args.prompt:
        p.error("give a prompt, or use --report")

    raw = args.prompt
    if args.file:
        raw += "\n\n" + Path(args.file).read_text()
    prompt = shorten(raw)

    # Route on the request itself, so words inside an attached file don't decide.
    name, reason = choose_model(args.prompt)
    if args.file and name == "haiku" and len(prompt) > 2000:
        name, reason = "sonnet", "large attached file"
    if args.model:
        name, reason = args.model, "you chose it"

    model = MODELS[name]
    est_in = estimate_tokens(prompt)
    worst = cost(name, est_in, model["max_tokens"])
    print(f"Model: {model['id']} ({reason})")
    print(f"Trimmed {len(raw) - len(prompt)} characters. About {est_in} input tokens, "
          f"at most ${worst:.4f} for this call.")

    if spent_today() + worst > DAILY_LIMIT:
        sys.exit(f"Blocked: this could pass your daily limit of ${DAILY_LIMIT:.2f}.")
    if not args.live:
        print("Practice mode: nothing was sent. Add --live to make the real call.")
        return

    try:
        import anthropic
    except ImportError:
        sys.exit("Install the library first: pip install anthropic")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set the ANTHROPIC_API_KEY environment variable first.")

    reply = anthropic.Anthropic().messages.create(
        model=model["id"],
        max_tokens=model["max_tokens"],
        messages=[{"role": "user", "content": prompt}],
    )
    used_in, used_out = reply.usage.input_tokens, reply.usage.output_tokens
    usd = cost(name, used_in, used_out)
    with LOG.open("a") as f:
        f.write(json.dumps({"date": dt.date.today().isoformat(), "model": name,
                            "in": used_in, "out": used_out, "cost": usd}) + "\n")

    print("\n" + "".join(b.text for b in reply.content if b.type == "text"))
    if reply.stop_reason == "max_tokens":
        print("\n[Answer was cut off at the output limit. Try a bigger model.]")
    print(f"\nUsed {used_in} in, {used_out} out: ${usd:.6f}")


if __name__ == "__main__":
    main()
