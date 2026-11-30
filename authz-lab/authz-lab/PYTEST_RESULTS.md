# Статус запуска тестов

В предоставленной среде отсутствует Flask, а сетевой доступ для установки зависимостей заблокирован, поэтому `pytest` здесь выполнить невозможно. Результат тестов не выдумывался.

Выполнена статическая проверка:

- `python -m py_compile python/app.py tests/test_authz_matrix.py tests/conftest.py tests/helpers.py` — успешно.

Для окончательной проверки в среде задания выполните:

```bash
cd python
pip install -r requirements.txt
python app.py

# в другом терминале
cd ../tests
pip install -r requirements.txt
pytest -q
```
