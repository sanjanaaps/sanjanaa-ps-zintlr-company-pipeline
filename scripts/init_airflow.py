"""Idempotent metadata setup and local-only demo account creation."""
import json
import subprocess

subprocess.run(["airflow", "db", "migrate"], check=True)
users = subprocess.run(["airflow", "users", "list", "--output", "json"],
                       check=True, capture_output=True, text=True)
# CLI logging can precede the JSON. Locate the actual array start.
existing = None
for offset, character in enumerate(users.stdout):
    if character != "[":
        continue
    try:
        candidate, _ = json.JSONDecoder().raw_decode(users.stdout[offset:])
    except json.JSONDecodeError:
        continue
    if isinstance(candidate, list) and all(isinstance(u, dict) and "username" in u for u in candidate):
        existing = candidate
        break
if existing is None:
    raise RuntimeError("Cannot parse Airflow user list; refusing to conceal initialization failure")
if not any(user["username"] == "airflow" for user in existing):
    subprocess.run(["airflow", "users", "create", "--username", "airflow",
                    "--password", "airflow", "--firstname", "Local", "--lastname", "Reviewer",
                    "--role", "Admin", "--email", "reviewer@example.invalid"], check=True)
