FROM python:3.11-slim

RUN python -m pip install --no-cache-dir \
    pytest==8.3.4 \
    pytest-cov==6.0.0 \
    ruff==0.11.0 \
    mypy==1.13.0

USER 1000:1000
WORKDIR /tmp
