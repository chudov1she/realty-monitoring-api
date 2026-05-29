"""
Запускает полный цикл мониторинга прямо сейчас — как будто сработал триггер 08:00 МСК.
Использует РЕАЛЬНЫЕ данные с ads-api.ru за вчера, сохраняет в БД, шлёт письмо.

Запуск:
    venv\Scripts\python.exe tests\run_now.py
"""
import sys
import time

sys.path.insert(0, "src")

from services.run_service import run_monitoring_job

print("=" * 60)
print("  ЗАПУСК МОНИТОРИНГА — РЕАЛЬНЫЕ ДАННЫЕ")
print("=" * 60)

t0 = time.time()
try:
    run_id = run_monitoring_job()
    elapsed = round(time.time() - t0, 1)
    print()
    print("=" * 60)
    print(f"  ГОТОВО  run_id={run_id}  за {elapsed}с")
    print("  Проверяйте почту!")
    print("=" * 60)
except Exception as e:
    elapsed = round(time.time() - t0, 1)
    print()
    print("=" * 60)
    print(f"  ОШИБКА за {elapsed}с: {e}")
    print("=" * 60)
    raise
