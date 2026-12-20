import importlib
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["JARVIS_ENV_FILE"] = str(ROOT / ".env.example")
os.environ["JARVIS_TEST_FILTRO_ITALIANO"] = str(ROOT / "test_support" / "voce" / "italiano.py")

impostazioni = importlib.import_module("impostazioni")
impostazioni.env["JARVIS_VOCE_CONFIG"] = str(ROOT / "test_support" / "voce" / "config.json")
