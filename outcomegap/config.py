"""Models, prices and run settings."""

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-6"
OPUS = "claude-opus-5-6"
RAVEN = "langchain/raven-1"

# USD per million tokens (input, output), standard API rates as of 2026-12.
PRICES = {HAIKU: (0.10, 0.50), SONNET: (2.00, 10.00), OPUS: (4.00, 20.00), RAVEN: (0.0, 0.0)}

# Set explicitly: it is the default for these models, and thinking cannot be
# configured off on Sonnet and Opus. No sampling parameters are sent.
EFFORT = "medium"
MAX_TOKENS = 8000
REPEATS = 3
CONCURRENCY = 8
DEFAULT_MAX_SPEND_USD = 30.0

WORDINGS = {HAIKU: ("A", "B"), SONNET: ("A", "B"), OPUS: ("A",)}
