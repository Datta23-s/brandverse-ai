"""The one import of LiteLLM (Rules.md P6: every model call goes through app/llm/gateway.py).

Importing LiteLLM fetches its model price map from the network unless told not to. The project
never uses LiteLLM's prices (cost comes from config/models.yaml), and tests must make no external
call (Rules.md §6), so the bundled map is selected BEFORE the import.
"""

import os

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
# LiteLLM calls `dotenv.load_dotenv()` at import unless LITELLM_MODE is not DEV, copying the
# repository's `.env` (GOOGLE_API_KEY among it) into os.environ. Settings reads the process
# environment even with `_env_file=None`, so every test that imported this module held a live key
# (found 3 November 2026) while CI, which has no `.env`, did not. The application reads `.env`
# through Settings only (Rules.md 3.1); LiteLLM must not.
os.environ.setdefault("LITELLM_MODE", "PRODUCTION")

import litellm  # noqa: E402 — must follow the environment switch above

litellm.suppress_debug_info = True

acompletion = litellm.acompletion
# Counts a streamed call's partial text when it is cut off (app/llm/streaming.py): an estimate.
token_counter = litellm.token_counter
from litellm.exceptions import (  # noqa: E402
    APIConnectionError,
    BadGatewayError,
    InternalServerError,
    RateLimitError,
    ServiceUnavailableError,
    Timeout,
)

__all__ = [
    "APIConnectionError",
    "BadGatewayError",
    "InternalServerError",
    "RateLimitError",
    "ServiceUnavailableError",
    "Timeout",
    "acompletion",
    "token_counter",
]
