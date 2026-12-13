import sys
from pathlib import Path

from google import genai

project_root = Path(__file__).resolve().parents[1]
package_src = project_root / "src"
if str(package_src) not in sys.path:
    sys.path.insert(0, str(package_src))

from code_review_agent.config import get_gemini_config


api_key, model = get_gemini_config()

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
