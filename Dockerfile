# CPU layout & HTTP API. Run vLLM independently and mount the layout model read-only.
ARG BASE=python:3.12-slim
FROM ${BASE} AS deps
ARG PIP_INDEX_URL=https://pypi.org/simple
WORKDIR /build
COPY pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache \
    pip install --timeout 120 uv && \
    python -c 'import tomllib; p=tomllib.load(open("pyproject.toml","rb"))["project"]; print(*p["dependencies"], *(i for k in ("layout","serve","eval") for i in p["optional-dependencies"][k]), sep="\n")' > requirements.txt && \
    uv pip install --index-url "$PIP_INDEX_URL" --target /packages -r requirements.txt
COPY README.md ./
COPY src/dtocr ./src/dtocr
COPY src/dtocr_speed ./src/dtocr_speed
RUN --mount=type=cache,target=/root/.cache pip wheel --no-deps --wheel-dir /wheelhouse .

FROM ${BASE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 DTOCR_LAYOUT_MODEL=/models/PP-DocLayoutV4
ARG DEBIAN_MIRROR=https://deb.debian.org
RUN sed -i "s@http://deb.debian.org@${DEBIAN_MIRROR}@g" /etc/apt/sources.list.d/debian.sources && \
    apt-get update && apt-get install -y --no-install-recommends libgomp1 libgl1 libglib2.0-0 fonts-noto-cjk \
    && sed -i "s@${DEBIAN_MIRROR}@https://deb.debian.org@g" /etc/apt/sources.list.d/debian.sources \
    && rm -rf /var/lib/apt/lists/* && useradd -m -u 10001 dtocr
COPY --from=deps /packages /usr/local/lib/python3.12/site-packages/
RUN --mount=type=bind,from=deps,source=/wheelhouse,target=/wheelhouse \
    pip install --no-cache-dir --no-index --no-deps /wheelhouse/*.whl && pip check
USER dtocr
WORKDIR /home/dtocr
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4)"]
ENTRYPOINT ["dtocr"]
CMD ["serve", "--host", "0.0.0.0"]
