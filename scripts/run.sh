#!/bin/bash
# Запуск бота с авто-рестартом (для VPS без Docker)
# Использование: bash scripts/run.sh

while true; do
    echo "[$(date)] Запуск бота…"
    python -m bot.main
    EXIT_CODE=$?
    echo "[$(date)] Бот остановлен с кодом $EXIT_CODE. Перезапуск через 5 секунд…"
    sleep 5
done
