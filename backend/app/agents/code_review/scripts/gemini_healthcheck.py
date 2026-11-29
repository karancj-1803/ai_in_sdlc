from pathlib import Path
import os

from google import genai


project_root = Path(__file__).resolve().parents[1]
env_path = project_root / ".env"

if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

api_key = os.getenv("GEMINI_API_KEY", "")
model = os.getenv("GEMINI_MODEL", "gemini-3.7-flash")

if not api_key:
    print("FAIL: GEMINI_API_KEY is not configured")
    raise SystemExit(2)

try:
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(model=model, contents="Reply only: OK")
    print("SUCCESS")
    print("Model:", model)
    print("Response:", (getattr(response, "text", "") or "").strip())
except Exception as exc:
    text = str(exc)
    print("FAIL:", type(exc).__name__)
    print(text[:1000])
    raise SystemExit(1)
