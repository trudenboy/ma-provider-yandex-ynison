# Переход Ynison на yandex-music-api

Дата проверки: 2026-10-02. Проверен `main` на фиксированном коммите
[`2776335c1fc8e4af2b6ab77e196bde251fc6be49`](https://github.com/MarshalX/yandex-music-api/commit/2776335c1fc8e4af2b6ab77e196bde251fc6be49)
от 2026-09-25: «Ynison переведён в стабильную версию: переподключение,
обработка ошибок сервера, методы управления и тесты (#726)».
Это исследование исходников; работа с реальным аккаунтом и плеером не проверялась.

## Решение

**Сейчас переход не нужен. В будущем библиотека — хороший кандидат для общего
протокольного слоя, после появления подходящих точек расширения и стабильного
релиза.** Это оценка совместимости, а не утверждение автора библиотеки.
У провайдера более широкий контракт: он представляет устройство-плеер,
обрабатывает собственные и чужие обновления, обновляет credentials и связывает
состояние Ynison с Music Assistant. Нынешний SDK по умолчанию представляет
дистанционный пульт. Простая замена клиента создаст поведенческие регрессии.

Предпочтительная граница будущей миграции: транспорт, handshake, типизированные
модели и классификация ошибок SDK; адаптер провайдера сохраняет echo detection,
слияние частичных событий, строгую/нестрогую отправку, обновление токена,
reconnect settling и player capabilities. AudioSource, ffmpeg, PCM, очередь
радио и владение сессией остаются обязанностями Music Assistant.

## Что реализовано

SDK содержит синхронный и асинхронный клиенты, билдеры сообщений и protobuf-модели.
Асинхронный `connect()` — долгоживущая корутина receive/reconnect loop;
`session()` запускает задачу, ждёт первый state и обеспечивает остановку.
Есть `on_state`, `on_error`, `send(request)`, pause/resume, next/previous и volume.
Listeners вызываются последовательно, асинхронные listeners ожидаются прямо
в receive-loop; долгие операции задерживают следующие события.
[Источник: client_async.py](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/client_async.py).

Handshake проходит redirector → ticket/session/host → state-host, передаёт OAuth,
Origin и device-info subprotocol. Каждое переподключение заново получает redirect.
Keepalive берётся из ответа redirector; fallback — 20/20 секунд.
Политика reconnect допускает бесконечные попытки или ограничение;
по умолчанию задержки 0/1/5/30 секунд плюс 0–250 мс jitter, поддерживается
`ynison-backoff-millis` сервера.
[Источник: _base.py](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/_base.py).

Транспорт — `websockets`, не `aiohttp`: open timeout 10 секунд, close timeout
0.1 секунды, лимит фрейма 64 MiB. Используются новые asyncio/sync API и fallback
legacy asyncio для websockets 13. В публичный клиент нельзя передать aiohttp
session, connector, transport factory, resolver или параметры proxy/TLS.
[Источник: _transport.py](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/_transport.py),
[конструктор](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/client_async.py#L57).

Протокол описан dataclasses `betterproto`: player status/queue, shuffle,
version, device capabilities, active device, session params, sync from EOV,
новая иерархия WaveQueue, генеративные/FM/video/local очереди и track metadata.
Это полезная база для сопровождения меняющегося протокола, хотя модель сама
не реализует проигрывание этих типов.
[Источник: ynison_state.py](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/models/ynison_state.py).

## Совместимость с текущим провайдером

| Область | SDK | Что требуется сохранить/добавить |
|---|---|---|
| Регистрация | `can_be_player=False`, remote controller, empty paused state | Player capabilities, имя конкретного MA-плеера, passive muting после каждого reconnect |
| Credentials | 401/403 терминальны; токен только при создании | Супервизор, который ограниченно обновляет токен и пересоздаёт клиент; shared one-refresh budget для пустого ticket/401/403 |
| Reconnect | Внутренний цикл, нет public connected/reconnected hook | Событие реального соединения, reset и двухсекундное settling |
| Ошибки сервера | Typed Unauthorized/Displaced/ServerError, backoff/go-away | Rebalance/not-served должны закрывать соединение даже если сервер не закрыл socket |
| Передача | `send` сообщает отсутствие/закрытие транспорта | Адаптация исключений, успешные status watermarks; server reject приходит отдельно, не подтверждается `send` |
| Состояние | Каждый JSON фрейм заменяет `latest_state` моделью | Merge частичных фреймов, field presence, собственные/чужие версии, disconnect sentinel |
| Queue | next/previous учитывает shuffle; выход за границу — exception | Repeat ONE/ALL, radio replenishment, edits и публикация full state в существующей семантике |
| HTTP/DNS | Новый самостоятельный websockets transport | Учитывать принятую в MA общую session/resolver/lifecycle политику; проверить proxy/TLS поведение |

Регистрация плеера **технически возможна** через public `send()` с самостоятельно
собранным `UpdateFullState`. Однако SDK сначала отправит собственную регистрацию
remote controller после каждого подключения. Чистая первая регистрация сейчас
требует переопределить приватный `_full_state_request()` или изменить SDK API.
Это причина избегать прямой подстановки, а не отсутствие player-моделей.
[Билдер](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/messages.py#L83),
[первая отправка](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/client_async.py#L261).

Ошибка displaced (`400090001`), authentication и любой `go_away_seconds` завершают
клиент. Другие error-фреймы передаются в `on_error`; `_dispatch` возвращается,
но receive-loop продолжает работу. Коды `300100001`/`300100002`, которые текущий
провайдер использует для переподключения при rebalance/not-served, отдельно
не обрабатываются. Отсюда вывод: нужно проверить сценарий error без socket close,
и обеспечить принудительный reconnect в адаптере/SDK.
[Классификация](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/_base.py),
[dispatch](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/client_async.py#L270).

Отсутствуют public token setter и token-refresh callback. Это не непреодолимый
барьер: supervisor может поймать `YnisonUnauthorizedError`, обновить music token
через текущий credential owner и создать новый клиент с прежним сохранённым
device_id. Пустой ticket классифицируется как обычный `YnisonError`, повторяется
без специального credential refresh. По умолчанию device_id выводится из токена;
для multi-instance MA обязательно передавать существующий постоянный id, иначе
смена токена изменит устройство, а два клиента одного токена столкнутся.
[Источник: _base.py](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/_base.py).

Echo detection SDK не предоставляет. `latest_state` заменяется каждым frame,
не выполняя merge. Публичный listener получает только модель, исходный JSON
и сведения о наличии полей ему не передаются.
[Источник: _parse_state_frame](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/_base.py#L266).

## Проверка сериализации

В изолированной `/tmp` среде Python 3.14.3, betterproto 1.2.5, websockets 17.1
выполнен microcheck настоящих моделей текущего commit:

```python
input = {
    "playerState": {
        "playerQueue": {
            "currentPlayableIndex": 0,
            "entityId": "test",
            "futureQueueField": {"key": "value"},
        },
        "status": {"paused": False, "progressMs": "15", "version": {}},
    },
    "futureTop": "keep",
}
# PutYnisonStateResponse().from_dict(input).to_dict():
{
    "playerState": {
        "status": {"progressMs": "15", "version": {}},
        "playerQueue": {"entityId": "test"},
    }
}
```

Подтверждено: неизвестные JSON поля теряются; explicit `paused=False` и
`currentPlayableIndex=0` при обычной `to_dict()` пропадают как defaults;
int64 сериализуется строкой; snake_case и camelCase вход принимаются.
Следовательно, model → dict нельзя использовать как прозрачную замену raw state
текущего клиента. Особенно опасны сохранение неизвестных queue fields при edits
и causal presence в status-only фреймах. Требуется raw/presence-aware callback
или адаптер до protobuf normalization. Результат относится к проверенной версии
betterproto, а не ко всем версиям диапазона `>=1.2.5,<3`.
[Зависимости](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/setup.py#L39),
[модели](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/models/ynison_state.py).

## Релизы и тесты

На дату проверки latest стабильный GitHub/PyPI релиз — `3.0.0`, опубликован
2026-04-18; Ynison в скачанном PyPI sdist этой версии **отсутствует**.
PyPI `3.1.0b2` опубликован 2026-04-19 и содержит старые `_client`/`_websocket`
модули; это не текущая сентябрьская стабилизация. `main` всё ещё сообщает
`__version__='3.1.0b2'`. Установка нынешнего PyPI beta по этому номеру не даёт
анализируемую реализацию. Поэтому перед миграцией нужен новый опубликованный
релиз и согласованный общий pin `yandex-music` с зависимым провайдером.
[GitHub release](https://github.com/MarshalX/yandex-music-api/releases/tag/v3.0.0),
[PyPI metadata](https://pypi.org/pypi/yandex-music/json),
[версия main](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/__init__.py#L1).

В current main extras `[ynison]` добавляют websockets и betterproto; базовый
`import yandex_music` не импортирует Ynison. Отдельный extra удобен для общего
владения зависимостью, но не делает runtime MA integration автоматической.
[setup.py](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/setup.py),
[ynison/__init__.py](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/yandex_music/ynison/__init__.py).

Тесты используют настоящий локальный WebSocket fake server, проверяют handshake,
reconnect, terminal errors, lifecycle, команды и callbacks; отдельно проверены
shuffle boundaries и clamping progress. Это сильнее одних mock-объектов, но
не доказывает работу в роли реального Ynison-плеера или отсутствие регрессий MA.
[Async tests](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/tests/test_ynison_client_async.py),
[fake server](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/tests/ynison_fake_server.py),
[message tests](https://github.com/MarshalX/yandex-music-api/blob/2776335c1fc8e4af2b6ab77e196bde251fc6be49/tests/test_ynison_messages.py).

Локальный запуск `test_ynison_client_async.py`, `test_ynison_errors.py`,
`test_ynison_messages.py`, `test_ynison_utils.py` в указанной изолированной среде:
**114 passed in 0.92s**. Для loopback fake server потребовался запуск вне sandbox;
исходники провайдера и его зависимости не менялись.

## Условия возвращения к миграции

1. Новый стабильный release, включающий current implementation; общий dependency pin.
2. Public начальная регистрация custom player, callback после каждого reconnect
   и настройка/инъекция транспорта либо согласованный для MA новый transport.
3. Raw JSON или достоверная field presence, сохранение неизвестных queue fields.
4. Supervisor для refresh credentials, settle, sentinel и принудительного reconnect
   по нужным server errors; ясная отмена/закрытие всех задач.
5. Contract tests на текущих provider fixtures: heartbeat/partial state, peer
   authoritative update, successful/failed outbound echoes, disconnect,
   shuffle/repeat, radio append, empty ticket/auth refresh и player registration.
6. Проверка реального аккаунта: появление устройства, выбор MA-плеера,
   play/pause/seek, reconnect без самопроизвольного старта и продолжительное радио.

Рациональный следующий шаг — небольшой изолированный эксперимент с адаптером
протокольного слоя после достижения пунктов 1–3. Переписывать весь провайдер ради
SDK не требуется: основная player/audio логика не покрывается библиотекой.
