"""Чтение диагностического трейса через Langfuse CLI без вывода ключей."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.config import Settings

settings = Settings()
env = os.environ.copy()
env["LANGFUSE_PUBLIC_KEY"] = settings.langfuse_public_key.get_secret_value()
env["LANGFUSE_SECRET_KEY"] = settings.langfuse_secret_key.get_secret_value()
env["LANGFUSE_BASE_URL"] = settings.langfuse_base_url
env["LANGFUSE_HOST"] = settings.langfuse_base_url
debug_dir = Path("logs/browser-debug")
trace_id = (debug_dir / "e2e-scroll-trace.txt").read_text(encoding="utf-8").strip()
command = [
    "npx.cmd",
    "langfuse-cli",
    "--host",
    settings.langfuse_base_url,
    "--api-version",
    "3",
    "api",
    "traces",
    "get",
    trace_id,
    "--json",
]
latest = subprocess.run(
    command[:6]
    + ["api", "traces", "list", "--limit", "1", "--order-by", "timestamp.desc", "--json"],
    env=env,
    text=True,
    encoding="utf-8",
    capture_output=True,
)
Path("logs/browser-debug/e2e-scroll-langfuse-latest.json").write_text(
    latest.stdout, encoding="utf-8"
)
if latest.returncode == 0:
    latest_data = json.loads(latest.stdout)["body"]["data"]
    print("Последний трейс:", latest_data[0]["id"] if latest_data else "отсутствует")
result = subprocess.run(command, env=env, text=True, encoding="utf-8", capture_output=True)
Path("logs/browser-debug/e2e-scroll-langfuse.json").write_text(result.stdout, encoding="utf-8")
print(result.stderr)
if result.returncode:
    print(result.stdout[:1500])
    raise SystemExit(result.returncode)
payload = json.loads(result.stdout)
body = payload["body"]
observations = body.get("observations", [])
summary = {
    "trace_id": body["id"],
    "имя": body["name"],
    "время_сек": body.get("latency"),
    "ошибки": [
        {"имя": item["name"], "сообщение": item.get("statusMessage")}
        for item in observations
        if item.get("level") == "ERROR"
    ],
    "результат": body.get("metadata", {}).get("attributes", {}).get("hh.e2e_result"),
}
print(json.dumps(summary, ensure_ascii=False, indent=2))
