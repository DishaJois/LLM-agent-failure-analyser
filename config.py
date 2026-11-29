"""Central configuration. Models and limits live here only."""
import os

from dotenv import load_dotenv

load_dotenv()  # GEMINI_API_KEY comes from .env; the google-genai client reads it

# A small model as the agent is deliberate: it fails more often, which gives
# more failures to analyze. The judge is a stronger model than the agent.
# "-latest" aliases move over time: each run record stores the exact model
# version Google served (model_version), and you can pin a fixed name here.
AGENT_MODEL: str = os.getenv("AGENT_MODEL", "gemini-flash-lite-latest")
JUDGE_MODEL: str = os.getenv("JUDGE_MODEL", "gemini-pro-latest")

MAX_STEPS: int = int(os.getenv("MAX_STEPS", "8"))
# Thinking tokens can count toward the output limit, so keep headroom.
MAX_TOKENS: int = int(os.getenv("MAX_TOKENS", "4096"))
JUDGE_MAX_TOKENS: int = int(os.getenv("JUDGE_MAX_TOKENS", "4096"))

RESULTS_DIR: str = "results"
SEARCH_CACHE: str = os.path.join(RESULTS_DIR, "cache_search.json")
TASKS_FILE: str = "tasks.json"
