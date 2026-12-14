#!/usr/bin/env python3
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
HOST = os.environ.get("FINSIGHT_HOST", "0.0.0.0")
PORT = int(os.environ.get("FINSIGHT_PORT", "8000"))
OPEN_BROWSER = os.environ.get("FINSIGHT_OPEN_BROWSER", "0") == "1"
FINSIGHT_VAULT = os.environ.get("FINSIGHT_VAULT_PATH")
def get_access_url() -> str:
    return f"http://{HOST}:{PORT}/"


BASE_URL = get_access_url()


def wait_for_server(process: subprocess.Popen[str], timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        try:
            with urlopen(f"http://127.0.0.1:{PORT}/", timeout=0.5) as response:
                return bool(response.status == 200)
        except (OSError, URLError):
            time.sleep(0.2)
    return False


def build_frontend() -> bool:
    print("Build frontend…", flush=True)
    result = subprocess.run(
        ["npm", "run", "build"], cwd=str(ROOT / "frontend"), capture_output=True, text=True
    )
    if result.returncode != 0:
        print("Frontend build gagal:", result.stderr, file=sys.stderr)
        return False
    print("Frontend build selesai.", flush=True)
    return True


def main() -> int:
    dist_index = ROOT / "frontend" / "dist" / "index.html"
    if not dist_index.is_file():
        print("Dashboard belum dibuild. Auto-build frontend…", flush=True)
        if not build_frontend():
            print("Frontend build gagal. Coba manual: cd frontend && npm run build", file=sys.stderr)
            return 1

    with socket.socket() as listener:
        try:
            listener.bind((HOST, PORT))
        except OSError:
            print(
                f"Port {PORT} sedang dipakai. Tutup server lama "
                f"atau ubah konfigurasi port.",
                file=sys.stderr,
            )
            return 1

    interpreter = ROOT / ".venv" / "bin" / "python"
    python_command = str(interpreter) if interpreter.is_file() else sys.executable
    dependency_check = subprocess.run(
        [python_command, "-c", "import uvicorn"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if dependency_check.returncode != 0:
        print(
            "Dependency backend belum lengkap (uvicorn tidak tersedia). "
            "Setup .venv dengan backend/requirements.txt terlebih dahulu.",
            file=sys.stderr,
        )
        return 1

    command = [
        python_command,
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        HOST,
        "--port",
        str(PORT),
    ]
    process = subprocess.Popen(command, cwd=ROOT, text=True)
    try:
        if not wait_for_server(process):
            print("Web server gagal start. Pastikan dependency backend terpasang.", file=sys.stderr)
            return process.returncode or 1
        print(f"Finsight Dashboard aktif: {BASE_URL}")
        if OPEN_BROWSER:
            webbrowser.open(BASE_URL)
        print("Tekan Ctrl+C untuk menghentikan web server.")
        process.wait()
        return process.returncode or 0
    except KeyboardInterrupt:
        print("\nMenghentikan Finsight Dashboard…")
        return 0
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
