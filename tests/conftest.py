import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
# Tests never call the real API; a dummy key lets the client be constructed.
os.environ.setdefault("ANTHROPIC_API_KEY", "test-dummy-key")
