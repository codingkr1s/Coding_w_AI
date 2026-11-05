# Image in which Wingman runs generated tests. Build once:  docker build -t wingman-sandbox:1 infra/sandbox
# Dependencies are fixed here on purpose: tests run with --network none, so nothing can be installed at run time.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN pip install pytest fastapi httpx pydantic uvicorn requests
WORKDIR /work
