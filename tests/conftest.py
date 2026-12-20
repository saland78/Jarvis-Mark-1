import os
from pathlib import Path

os.environ["JARVIS_ENV_FILE"] = str(Path(__file__).resolve().parents[1] / ".env.example")
