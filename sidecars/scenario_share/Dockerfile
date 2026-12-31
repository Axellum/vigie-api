# The share of ECMWF's scenarios with rain, once a day (see scenario_share.py and README.md). An image of its own, never the API's.
#
#   docker build -t vigie-scenario-share sidecars/scenario_share
#   docker run --rm -v vigie-scenarios:/out vigie-scenario-share
FROM python:3.13-slim

LABEL org.opencontainers.image.title="Vigie scenario share" \
      org.opencontainers.image.description="How many of ECMWF's 51 scenarios see rain in the daytime in France, written once a day for the Vigie API." \
      org.opencontainers.image.source="https://github.com/Axellum/vigie-api" \
      org.opencontainers.image.licenses="MIT AND GPL-2.0-only"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt ./
RUN pip install --root-user-action=ignore -r requirements.txt
COPY scenario_share.py LICENSE ./

# A user with no shell and no home; /out is the only place it can write.
RUN useradd --uid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin vigie \
 && mkdir /out \
 && chown vigie:vigie /out
USER vigie
VOLUME /out

CMD ["python", "scenario_share.py", "/out"]
