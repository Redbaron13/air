# Generic container for AIRFILE and pipeline jobs.
# Cloud Run, Hetzner, and any other container host can run this image.
# AIRFILE_MODE stays pilot. Production cutover is not activated here.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    AIR_DATABASE_PROVIDER=sqlite \
    AIR_STORAGE_PROVIDER=filesystem \
    AIRFILE_MODE=pilot \
    AIRFILE_BIND_HOST=0.0.0.0

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY pipeline/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY . /app

RUN useradd --create-home --uid 10001 air \
    && chown -R air:air /app
USER air

EXPOSE 8080

# The image does not listen by itself. Override the command with the desk,
# a one-shot job, or the review console image in Dockerfile.review.
CMD ["python3", "airfile/doctor.py"]
