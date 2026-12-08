"""Generate the deployable public Kakao Maps JavaScript key config.

Kakao JS keys are domain-restricted public client identifiers.  REST and MOLIT
keys remain in .env and are never copied to deployable files.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def env_value(name: str) -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip()
    return ""


key = env_value("KAKAO_JS_KEY")
if not key:
    raise SystemExit("ERROR: KAKAO_JS_KEY is absent from local .env; config.js not generated.")
(ROOT / "config.js").write_text("window.DEUNGGI_CONFIG = " + json.dumps({"KAKAO_JS_KEY": key}) + ";\n", encoding="utf-8")
print("generated config.js with KAKAO_JS_KEY only")
