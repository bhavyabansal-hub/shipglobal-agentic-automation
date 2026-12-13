# Same image on laptops and Jenkins. Browsers come preinstalled.
# The Playwright image tag MUST match the playwright version pinned in pyproject.toml.
FROM mcr.microsoft.com/playwright/python:v1.66.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    HEADLESS=true

WORKDIR /app

# Dependencies first (cached layer), from the lock file only.
COPY requirements.lock ./
RUN pip install -r requirements.lock

COPY . .
RUN pip install --no-deps -e .

CMD ["python", "-m", "sgauto", "--help"]
