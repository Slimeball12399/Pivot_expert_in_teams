# Board simulator, wire format v2: one simulator per board (run_boards.py),
# each with its own UI port from 8088 up.
# Settings (board ids, tokens, server) come from .env, see .env.example.
#   docker compose up --build
# or without compose, from this folder:
#   docker build -t pivot-board-sim .
#   docker run --rm -p 8088:8088 --env-file .env pivot-board-sim
FROM python:3.13-slim
WORKDIR /sim
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY wire_v2.py esp32_sim.py run_boards.py ui.html ./
ENV SIM_UI_HOST=0.0.0.0 \
    SIM_UI_PORT=8088 \
    PYTHONUNBUFFERED=1
# The first board's UI; the next boards' are 8089, 8090, ...
EXPOSE 8088
ENTRYPOINT ["python", "run_boards.py"]
