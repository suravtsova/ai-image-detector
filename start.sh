#!/bin/bash
cd "$(dirname "$0")"

if [ ! -f .env ] || ! grep -q "AIORNOT_API_KEY=." .env; then
  echo "⚠️  API ключ не задан!"
  echo ""
  echo "1. Зарегистрируйтесь на https://aiornot.com"
  echo "2. Получите API ключ в разделе Dashboard → API Keys"
  echo "3. Откройте файл .env и вставьте ключ:"
  echo "   AIORNOT_API_KEY=your_key_here"
  echo ""
  read -p "Нажмите Enter чтобы запустить в любом случае (без ключа анализ недоступен)..."
fi

echo "🚀 Запускаем AI Image Detector на http://localhost:8000"
python3 -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
