"""Validate Compose and inspect engine availability without printing environment data."""

import subprocess

for label, command in [
    ("Compose configuration", ["docker", "compose", "config", "--quiet"]),
    ("Docker engine", ["docker", "info", "--format", "{{.ServerVersion}}"]),
]:
    try:
        result = subprocess.run(command, capture_output=True, timeout=20)
        print(f"{label}: {'OK' if result.returncode == 0 else 'unavailable'}", flush=True)
        if result.returncode and label == "Compose configuration":
            print(result.stderr.decode(errors="replace")[:1000])
    except subprocess.TimeoutExpired:
        print(f"{label}: timed out", flush=True)
