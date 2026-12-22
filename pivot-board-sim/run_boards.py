"""Runs one board simulator (esp32_sim.py) per board, the Docker image's
entrypoint. SIM_DEVICE_ID and SIM_TOKEN may each hold a comma-separated list,
paired in order (the first number with the first token, and so on); each board
gets its own web UI port, counting up from SIM_UI_PORT (8088, 8089, ...). One
board (no commas) runs exactly as esp32_sim.py alone would.

  SIM_DEVICE_ID=1234567890,2233445566
  SIM_TOKEN=tokenA,tokenB            -> UI on 8088 and 8089

Arguments are passed on to every board (docker run ... pivot-board-sim --loss 0.1).
Every line a board prints starts with its number, so they can be told apart
in one log. A board that stops is logged and the others keep running; stopping
the container (SIGTERM, Ctrl+C) stops them all.
"""
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

SIM = Path(__file__).with_name("esp32_sim.py")


def split(name: str, default: str) -> list[str]:
    """The comma-separated values of an environment variable, without spaces or empty ones."""
    return [value.strip() for value in os.environ.get(name, default).split(",") if value.strip()]


def relay(board_id: str, stream) -> None:
    """Prints a board's output line by line, each line starting with its number."""
    for line in stream:
        print(f"[board {board_id}] {line}", end="", flush=True)


def main() -> int:
    ids = split("SIM_DEVICE_ID", "1")
    tokens = split("SIM_TOKEN", "demo-token-1")
    if len(ids) != len(tokens):
        print(f"SIM_DEVICE_ID has {len(ids)} board numbers but SIM_TOKEN has {len(tokens)} tokens; "
              "give one token per board, in the same order.", file=sys.stderr)
        return 2
    first_port = int(os.environ.get("SIM_UI_PORT", "8088"))

    boards = []
    for index, (board_id, token) in enumerate(zip(ids, tokens)):
        # Port 0 is no UI, for every board.
        port = first_port + index if first_port else 0
        # Each board's own number, token and UI port; everything else from the shared environment.
        environment = {**os.environ, "SIM_DEVICE_ID": board_id, "SIM_TOKEN": token,
                       "SIM_UI_PORT": str(port), "PYTHONUNBUFFERED": "1"}
        process = subprocess.Popen([sys.executable, str(SIM), *sys.argv[1:]], env=environment,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=relay, args=(board_id, process.stdout), daemon=True).start()
        print(f"[launcher] board {board_id}: " + (f"UI on port {port}" if port else "no UI"), flush=True)
        boards.append((board_id, process))

    def stop(signum, frame):
        for _, process in boards:
            if process.poll() is None:
                process.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    failed = False
    for board_id, process in boards:
        code = process.wait()
        if code not in (0, -signal.SIGTERM):
            failed = True
            print(f"[launcher] board {board_id} stopped with exit code {code}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
