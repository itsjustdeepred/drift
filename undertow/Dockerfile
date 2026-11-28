FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY undertow ./undertow
COPY nd_playlists.py ./
# Runs fine as any uid (e.g. `user: 1000:1000` in compose): everything written goes to the data dir.
# yt-dlp self-updates at startup (setting downloads.youtube.auto_update) into $UNDERTOW_DATA/pyuser.
ENV UNDERTOW_DATA=/data HOME=/data PYTHONUSERBASE=/data/pyuser PATH=/data/pyuser/bin:$PATH PYTHONUNBUFFERED=1
EXPOSE 8095
VOLUME ["/data"]
CMD ["python", "-m", "undertow"]
