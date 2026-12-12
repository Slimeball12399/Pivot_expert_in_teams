# Board simulator, wire format v2.
#   docker build -t pivot-board-sim simulator
#   docker run --rm -p 8088:8088 -e SIM_HOST=host.docker.internal -e SIM_BENCH=1 pivot-board-sim
FROM python:3.13-slim
WORKDIR /sim
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY wire_v2.py esp32_sim.py ui.html ./
ENV SIM_UI_HOST=0.0.0.0 \
    SIM_UI_PORT=8088 \
    PYTHONUNBUFFERED=1
EXPOSE 8088
ENTRYPOINT ["python", "esp32_sim.py"]
