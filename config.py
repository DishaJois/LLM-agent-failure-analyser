"""Central configuration. Models and limits live here only."""
import os

from dotenv import load_dotenv

load_dotenv()

# A small model as the agent is deliberate: it fails more often, which gives
# more failures to analyze. The judge is a stronger model than the agent.
AGENT_MODEL: str = os.getenv("AGENT_MODEL", "claude-haiku-5-5")
JUDGE_MODEL: str = os.getenv("JUDGE_MODEL", "claude-sonnet-5-5")

# Effort controls thinking depth / token spend ("low", "medium", "high", ...).
AGENT_EFFORT: str = os.getenv("AGENT_EFFORT", "medium")
JUDGE_EFFORT: str = os.getenv("JUDGE_EFFORT", "low")

MAX_STEPS: int = int(os.getenv("MAX_STEPS", "8"))
# Thinking tokens count toward max_tokens, so keep headroom above the guide's 1024.
MAX_TOKENS: int = int(os.getenv("MAX_TOKENS", "4096"))
JUDGE_MAX_TOKENS: int = int(os.getenv("JUDGE_MAX_TOKENS", "2048"))

RESULTS_DIR: str = "results"
SEARCH_CACHE: str = os.path.join(RESULTS_DIR, "cache_search.json")
TASKS_FILE: str = "tasks.json"
