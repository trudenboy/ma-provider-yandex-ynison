# YandexMusicLMS 0.788 и yandex-music-api 3.2.2

Проверено 2026-10-16. Сопоставлены опубликованные артефакты, исходники и текущий
код Ynison, а также локальный связанный `ma-provider-yandex-music`.
Runtime-код и зависимости не изменялись; тестирование новой версии и проверка
на физических плеерах не выполнялись.

## Основной вывод

Для надёжности Ynison полезнее изучить обработку серверных ошибок и параметры
keepalive, чем просто обновить Python API. В API 3.2.2 нет изменений транспорта
или передачи звука. Причина заявленного отключения Sendspin пока не установлена:
без синхронных логов нельзя связать её с конкретным пунктом этих релизов.

## YandexMusicLMS 0.788: сравнивать нужно ZIP

[Релиз 0.788](https://github.com/chernyshalexander/YandexMusicLMS/releases/tag/v0.788)
опубликован 2026-10-16 07:56:24 UTC. Это плагин LMS на Perl, а не наша зависимость.
Заимствовать можно протокольные идеи и сценарии проверок.

На момент проверки [сравнение Git-тегов](https://github.com/chernyshalexander/YandexMusicLMS/compare/v0.787...v0.788)
показывает identical: оба указывают на
`7273b4c3c0c44497e52ce036f6571856a0efcca9`. Но опубликованные ZIP различаются:

- [ym0787.zip](https://github.com/chernyshalexander/YandexMusicLMS/releases/download/v0.787/ym0787.zip):
  SHA256 `e7fb6491c39940b3192bea893289e19a5239272c352da3dda4cdfd23b89ba10c`.
- [ym0788.zip](https://github.com/chernyshalexander/YandexMusicLMS/releases/download/v0.788/ym0788.zip):
  SHA256 `3736cfd6c2f6a1754d7cd55ad6b2f8bf1da30616eaf2445bb32c160b7917a70f`.

Изменены `Ynison.pm`, `Plugin.pm`, `install.xml`. Выводы ниже основаны на коде
в ZIP, поскольку исходники по Git-тегу не отражают опубликованные изменения.

| Изменение в ZIP 0.788 | Состояние у нас | Практическое действие |
| --- | --- | --- |
| Чтение ошибок из `details` или `extra_headers` | `_message_loop` читает только `details`, без проверки его типа | Высокий приоритет: нормализовать оба формата, покрыть malformed/null payload и одинаковую классификацию кодов |
| Различение queue boundary, progress error, device displaced и server cooldown | Специально распознаются только числовые rebalance/not-served коды `300100001/300100002`; остальные логируются и пропускаются | Ввести явную классификацию, диагностику и политику восстановления; текстовые коды из LMS считать примерами реализации, не спецификацией сервера |
| `ynison-go-away-for-seconds`, ограниченный в LMS диапазоном 5–60 секунд | Серверная задержка не читается, используется собственная лестница 5/10/30/60 с jitter | Изучить реальные ответы сервера и принять отдельную политику; ограничение LMS 60 сек не переносить автоматически |
| Progress каждые 5 секунд и ограничение длительностью трека | Уже есть `_PROGRESS_SYNC_INTERVAL = 5.0` и clamp в `_send_progress_to_ynison` | Повторная реализация не нужна |
| Строковые version/timestamps/progress | Уже есть `make_version_block`, `_message_meta`, нормализация входящего состояния | Сохранить существующий контракт |
| Двухсекундный settle, mute passive events, echo по авторству queue+status | Уже реализовано; дополнительно есть причинная фильтрация status echo | Не заменять более простым LMS-фильтром |
| Клонирование очереди с сохранением `wave_queue` и других полей | У нас используется deepcopy полного состояния/очереди | Сохранить; не собирать очередь из ограниченного списка известных полей |
| Пополнение RADIO/WAVE у конца очереди | RADIO уже есть, с generation guards и сериализацией мутаций | WAVE добавлять только при подтверждённом wire-сценарии; LMS callback не копировать без защиты от смены очереди |
| Двусторонняя громкость, debounce 200 мс | Отдельный открытый provider PR #190 | Продолжать существующий PR, не создавать дубликат; debounce оценить при rapid-change тестах |
| Интерполяция позиции по timestamp и playback_speed | `YnisonState.progress_ms` читает сырое progress_ms | Возможное улучшение seek/handoff; сначала проверить смысл timestamp, нулевые/чужие/устаревшие версии и влияние на causal echo |
| Отправка WebSocket frames больше 65535 байт | Это исправление собственного Perl encoder; у нас aiohttp | Encoder не переносить; отдельный аудит входного лимита для больших очередей возможен |

Для `400090001` реализации расходятся: LMS повторно подключается, а MarshalX
считает вытеснение другим устройством терминальным. Нельзя слепо копировать
reconnect: два клиента с одинаковым device_id могут вытеснять друг друга.

Локальные точки проверки: `provider/ynison_client.py` — `_get_redirect_ticket`,
`_connect_state`, `_message_loop`, `_reconnect`, `mutate_player_state`;
`provider/provider.py` — `_sync_progress`, `_send_progress_to_ynison`,
`_on_ynison_state_update`. [PR #190](https://github.com/trudenboy/ma-provider-yandex-ynison/pull/190)
остаётся отдельной работой по громкости; ручная матрица в его описании не закрыта.

## yandex-music-api 3.2.2

[Релиз](https://github.com/MarshalX/yandex-music-api/releases/tag/v3.2.2)
опубликован 2026-10-10 23:48:08 UTC, commit
`9ca132e5c18a72aab779c1fc68c169380a9357d0`.
[Diff 3.2.1 → 3.2.2](https://github.com/MarshalX/yandex-music-api/compare/v3.2.1...v3.2.2)
содержит три коммита: диагностику неизвестных полей (#749), исправления моделей
(#750) и релиз (#751). Файлы Ynison, streaming/file-info и reconnect не менялись.

- `Search.*`, `Playlist.owner`, `MadeFor.case_forms`, `CustomWave.position`,
  `Station.geocell_icon` стали optional. Это уменьшает ложные предупреждения о
  схеме. В default `strict=False` отсутствие required-поля уже раньше давало
  `None` с предупреждением, поэтому обещать устранение падений нельзя.
- `SchemaMismatch.unknown_field_shapes` показывает структуру типов без значений.
  Полезно для отчётов о новых полях; связанный provider сейчас не включает
  `report_unknown_fields=True`, автоматически эта диагностика не активируется.
- `Track.isrc` полезен для сопоставления треков между сервисами; локальный parser
  связанного provider пока не переносит его в MA ExternalID.ISRC.
- `Track.ugc_artist_name` может стать fallback исполнителя UGC при пустом artists.
- `Track.pub_date` и `podcast_episode_type` полезны для подкастов после проверки
  контракта MA. Изображения, trailers, clips и banner имеют меньший приоритет.
- `TrackShort.original_shuffle_index` относится к API-плейлистам и не заменяет
  `player_queue.shuffle_optional.playable_indices` в протоколе Ynison.

### Где обновлять

В Ynison нет зависимости или импортов `yandex_music`: manifest фиксирует только
`ya-passport-auth[ma]==2.2.0`, аудио получается через linked provider и его
`get_stream_details`. В локальном `ma-provider-yandex-music` manifest и generated
pyproject фиксируют `yandex-music[async]==3.2.1`. Обновление нужно делать там,
согласовав lock и агрегированные MA requirements/пины других providers.

Перед обновлением стоит проверить parser плейлиста без owner: сейчас fallback
на logged-in uid может объявить такой плейлист редактируемым. Это существующий
потенциальный риск, а не доказанный новый дефект 3.2.2. Поиск уже проверяет
наличие optional-секций.

### Что не является новинкой 3.2.2

[3.1.0](https://github.com/MarshalX/yandex-music-api/releases/tag/v3.1.0) уже добавил
Ynison, rotor sessions, server keepalive/backoff и типизированные ошибки.
[3.2.0](https://github.com/MarshalX/yandex-music-api/releases/tag/v3.2.0) добавил
`tracks_file_info`, lossless/encraw, JSON backends, py.typed и schema diagnostics.
Linked provider уже использует `tracks_file_info`. Его Range/AES-CTR streaming
не стоит заменять на загрузку целого файла через high-level downloader.

Исходники MarshalX полезны как независимый ориентир:
[`_base.py`](https://github.com/MarshalX/yandex-music-api/blob/v3.2.2/yandex_music/ynison/_base.py)
читает `details`/`extra_headers`, server backoff и redirect keepalive params;
[`client_async.py`](https://github.com/MarshalX/yandex-music-api/blob/v3.2.2/yandex_music/ynison/client_async.py)
передаёт interval/timeout транспортному клиенту. Наш redirect helper возвращает
только host/ticket/session_id, а heartbeat фиксирован на 30 секундах. Это повод
для отдельного аудита, но не новшество patch-релиза 3.2.2.

Полная замена нашего клиента требует отдельного сравнения контрактов:
регистрация реального плеера, AudioSource ownership, refresh linked credentials,
strict sends, queue generations, echo, RADIO и recovery semantics.

## Предлагаемый порядок работ

1. Для отключения Sendspin собрать общую временную шкалу MA/Sendspin/ffmpeg/Ynison:
   первая ошибка, WS close code, server error, active-device transition,
   Source unselection, EOF/cancellation и следующий reconnect. Проверить обычный
   трек, границу треков, RADIO, паузу/возобновление и длительную сессию. Релизные
   изменения дают гипотезы, но пока не подтверждают причину пропажи звука.
2. Подготовить ограниченный transport PR: error normalization/classification,
   учёт redirect keepalive и обоснованная политика server backoff/go-away.
   Regression tests сначала red: details/extra_headers/null, in-band auth,
   rebalance, displaced, server cooldown, корректная отмена и единственный
   reconnect. Сохранить правила владения и причинную фильтрацию echo.
3. Отдельно dependency PR 3.2.1 → 3.2.2 в Yandex Music: resolver, полный набор
   тестов, mypy с настоящей библиотекой, optional owner/search и StreamDetails
   smoke. Совместимость пока не подтверждена установкой/тестами.
4. Отдельными изменениями — ISRC/UGC и дата подкаста; громкость продолжать в #190.

Этот документ фиксирует анализ; реализация, merge и выпуск не выполнялись.
