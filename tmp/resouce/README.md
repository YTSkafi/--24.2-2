# Аватар через WebSocket

Небольшой сервер и HTML-страница для OBS. Страница показывает аватар,
а новая картинка приходит по WebSocket и заменяет её без перезагрузки.

## Что нужно

- Python 3.10+
- пакеты `aiohttp` и `websockets`
- `pillow` нужен только для теста

```bash
pip install aiohttp websockets pillow
```

## Запуск

Перейти в папку:

```bash
cd tmp/resouce
```

Запустить сервер:

```bash
python avatar_ws_server.py
```

По умолчанию он слушает `127.0.0.1:8765`:

- страница: `http://127.0.0.1:8765/`
- страница со статусом соединения: `http://127.0.0.1:8765/?debug=1`

## OBS

1. Добавить источник **Browser**.
2. URL: `http://127.0.0.1:8765/`.
3. Ширина и высота: например, `1920x1080`.
4. Фон страницы уже прозрачный, отдельно включать ничего не нужно.
5. Если страница уже была открыта, нажать **Refresh cache of current page**.

## Отправка картинки

```bash
python send_avatar.py images/default.png
```

Или любую другую из `images/`:

```bash
python send_avatar.py images/happy.png
```

Скрипт печатает ответ сервера:

```json
{"type": "ack", "seq": 1, "bytes": 33474}
```

`seq` — номер обновления. Страница получает его вместе с картинкой.

## Формат сообщения

Клиент отправляет на `ws://127.0.0.1:8765/send`:

```json
{
  "type": "avatar",
  "name": "happy.png",
  "mime": "image/png",
  "data": "<base64>"
}
```

Сервер добавляет `seq` и рассылает всем страницам:

```json
{
  "type": "avatar",
  "name": "happy.png",
  "mime": "image/png",
  "data": "<base64>",
  "bytes": 780,
  "seq": 2
}
```

HTML делает:

```js
img.src = `data:${msg.mime};base64,${msg.data}`;
```

Поэтому перезагружать страницу не нужно.

## Проверка

```bash
python test_avatar_ws.py
```

Тест запускает сервер на свободном порту, проверяет начальную картинку,
отправляет новую через `/send` и сравнивает байты. Ожидаемый вывод:

```
initial image ok
image update ok, seq = 1
OK
```

## Файлы

- `avatar_ws_server.py` — HTTP и WebSocket сервер.
- `avatar_ws.html` — страница для OBS.
- `send_avatar.py` — отправка картинки из консоли.
- `test_avatar_ws.py` — проверка протокола.
- `images/default.png` — картинка по умолчанию.
- `images/` — остальные эмоции: `good`, `happy`, `smart`, `stupid`,
  `upset`, `zloy`, `brutal`.

## Если что-то не работает

- Порт занят: запустить на другом порту.
  ```bash
  python avatar_ws_server.py --port 8766
  ```
  Тогда URL в OBS тоже должен быть с `8766`.
- В OBS старая картинка: нажать **Refresh cache of current page**.
- Нет соединения: открыть `http://127.0.0.1:8765/` и проверить, что
  сервер не закрыт.
- Картинка не меняется: смотреть статус на `?debug=1`; там видно
  `connected`, номер `seq` и имя файла.

Сервер не требует авторизации и слушает только localhost. Наружу его
лучше не открывать.
