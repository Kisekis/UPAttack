FROM python:3.11-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    make \
    pkg-config \
    gcc \
    g++ \
    sqlite3 \
    libsqlite3-dev \
    libcjson-dev \
    openssl \
    libssl-dev \
    libxml2 \
    libxml2-dev && \
    rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://deb.nodesource.com/setup_18.x | bash - && \
    apt-get install -y --no-install-recommends \
    nodejs && \
    npm install -g \
        typescript \
        recheck \
        xmldom \
        xpath \
        sqlite3 \
        jsonwebtoken && \
    rm -rf /var/lib/apt/lists/*

ENV NODE_PATH=/usr/lib/node_modules

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir \
        pytest \
        pytest-forked \
        requests \
        pyjwt \
        lxml \
        pycryptodome

WORKDIR /app