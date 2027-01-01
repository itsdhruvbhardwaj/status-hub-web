FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN python3 -m venv /opt/env && /opt/env/bin/pip install --no-cache-dir -r requirements.txt
COPY sw.js manifest.webmanifest index.html Icon.png server.py ./
COPY assets/icon-192.png assets/instagram.png assets/yt_icon_red_digital.png assets/headername.png assets/maddsdark.png ./assets/
ENV STATUS_HOSTED=1 PORT=8080 PYTHONUNBUFFERED=1
USER node
EXPOSE 8080
CMD ["/opt/env/bin/python","server.py"]
