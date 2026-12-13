import subprocess
import sys
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent

processes = []

try:
    receiver = subprocess.Popen(
        [sys.executable, "-u",
         "receiver_live_batteries_updated.py"],
        cwd=ROOT
    )
    processes.append(receiver)

    dashboard = subprocess.Popen(
        [
            sys.executable,
            "-m", "streamlit", "run",
            "trustcell_live_visual_dashboard.py",
            "--server.address=0.0.0.0",
            "--server.port=" + os.environ.get("PORT", "8501"),
            "--server.headless=true"
        ],
        cwd=ROOT
    )
    processes.append(dashboard)

    while True:
        for process in processes:
            if process.poll() is not None:
                raise RuntimeError(
                    "A TrustCell service stopped unexpectedly."
                )
        time.sleep(1)

except KeyboardInterrupt:
    print("Stopping TrustCell services...")

finally:
    for process in processes:
        if process.poll() is None:
            process.terminate()

    for process in processes:
        process.wait()
