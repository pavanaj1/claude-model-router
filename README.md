# Claude Model Router

Picks a Claude model for each request, logs cost and enforces a daily spending limit.

## Try it (free practice mode)

    python router.py "Translate hello into Hindi"

## Real calls (paid API)

    pip install anthropic
    export ANTHROPIC_API_KEY=your-key   # never commit your key
    python router.py --live "your request"
    python router.py --report

Set `ROUTER_DAILY_LIMIT` to change the $0.50 daily limit.
Prices are written into `router.py`; check them against the official pricing page.
