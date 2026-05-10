FROM python:3.12-slim

WORKDIR /app

# Системные зависимости для aiosqlite
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Создаём директорию для данных БД
RUN mkdir -p /app/data

CMD ["python", "-m", "bot.main"]
