"""Central configuration. Models and limits live here only."""
import os

from dotenv import load_dotenv

load_dotenv()

# Everything runs locally on Ollama: free, no API key.
OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")

# A small model as the agent is deliberate: it fails more often, which gives
# more failures to analyze. Ideally the judge is a stronger model than the agent
# (e.g. JUDGE_MODEL=qwen2.5:7b after `ollama pull qwen2.5:7b`); with 8 GB RAM the
# default reuses the agent model, so validate the judge against human labels.
AGENT_MODEL: str = os.getenv("AGENT_MODEL", "llama3.2:3b")
JUDGE_MODEL: str = os.getenv("JUDGE_MODEL", "llama3.2:3b")

MAX_STEPS: int = int(os.getenv("MAX_STEPS", "8"))
MAX_TOKENS: int = int(os.getenv("MAX_TOKENS", "1024"))       # num_predict per call
JUDGE_MAX_TOKENS: int = int(os.getenv("JUDGE_MAX_TOKENS", "400"))
# j1 = original judge prompt, j2 = checklist + one example per label (see classify.py)
JUDGE_PROMPT_VERSION: str = os.getenv("JUDGE_PROMPT_VERSION", "j2")
NUM_CTX: int = int(os.getenv("NUM_CTX", "8192"))             # context window per call
# temperature 0 + fixed seed makes local runs much more repeatable
TEMPERATURE: float = float(os.getenv("TEMPERATURE", "0"))
SEED: int = int(os.getenv("SEED", "42"))

RESULTS_DIR: str = "results"
SEARCH_CACHE: str = os.path.join(RESULTS_DIR, "cache_search.json")
TASKS_FILE: str = "tasks.json"
