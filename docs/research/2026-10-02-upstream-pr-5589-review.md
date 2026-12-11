# PR #5589: состояние, замечания и варианты решения

Проверено 2 октября 2026 через GitHub REST и GraphQL API. Публичная HTML-страница
возвращала старый снимок v4.1.2; сведения ниже получены из актуального API.

## Текущий снимок

- [PR #5589](https://github.com/music-assistant/server/pull/5589) открыт как draft.
- Заголовок и описание обновлены до v4.3.4; upstream-база — v3.4.2.
- Head: `04f97eef55d152275afc45492f6bdd55a850eebf`;
  base: `ef4ba48c30edc6225a820b7a581966a775108d99`.
- GitHub сообщает `MERGEABLE`, но merge state — `BLOCKED`.
- Diff: 28 файлов, 4430 добавлений и 1078 удалений.
- Lint, pytest, provider-scope и policy/template checks успешны. Dependency
  Security Review на момент последней проверки остаётся pending.
- Одобрения человеческого reviewer нет. Последний Copilot review — 7 сентября;
  текущий v4.3.4 не получил нового Copilot review.

## Что просит OzGav

В [комментарии 7 сентября](https://github.com/music-assistant/server/pull/5589#issuecomment-5571032396)
OzGav объясняет перевод в draft открытыми замечаниями Copilot и просит объяснить
решение во всех ранее закрытых обсуждениях. Значок resolved не заменяет ответа.

Сейчас имеются 18 review threads, из них 14 resolved и 4 unresolved. В 11 из
14 resolved threads нет ответа trudenboy. Все страницы GraphQL проверены:
`hasNextPage=false`; ответы внутри threads также полностью доступны.

В [комментарии 12 августа](https://github.com/music-assistant/server/pull/5589#issuecomment-5267299631)
он отдельно просил сузить широкие `except Exception` и использовать ошибки MA
в подходящих местах. Provider.py значительно исправлен, но YnisonClient всё ещё
содержит широкие обработчики и несколько RuntimeError. Их нужно объяснить по
назначению: cleanup с повторным raise, ошибка транспортной границы, ошибка
callback и programming error требуют разного поведения.

В текущем YnisonClient пять `except Exception`: initial connect, необязательный
`update_session_params`, state-update callback, message loop и reconnect loop.
Особенно важны connect/reconnect: они классифицируют любую ошибку как повод для
retry, включая программные дефекты. Ожидаемые network/transport ошибки следует
перечислить явно; для оставшихся broad boundaries нужен авторский rationale.
RuntimeError при запрете смены плеера сейчас нужен из-за явного core catch;
замена на ActionUnavailable требует согласованного изменения core контракта.

## Четыре открытых обсуждения

| Обсуждение | Проверка текущего кода | Варианты решения |
| --- | --- | --- |
| [PCM restart теряет ownership](https://github.com/music-assistant/server/pull/5589#discussion_r3947567761) | Подтверждено локальным harness: generator-ended event пробуждает transition, но реальный core lifecycle-wrapper вызывает `on_source_unselected`, очищающий владельца; проверка transition отменяет restart, `play_media` не вызывается. | Предпочтительно: отдельное намерение restart, привязанное к owner/session/generation, сохраняющееся при ожидаемом teardown и отменяемое при stop/handoff/unload. Альтернатива: расширить core lifecycle причиной teardown отдельным совместимым PR. Нельзя просто отключить освобождение владельца для всех случаев. |
| [Repeat/shuffle перезаписывают друг друга](https://github.com/music-assistant/server/pull/5589#discussion_r3947567806) | Подтверждено: repeat ALL отправляется, но пока echo не пришло, shuffle строит полный state из прежнего NONE и отправляет его обратно. | Единое pending queue state плюс сериализация мутаций и reconciliation с authoritative echo. Альтернатива: удерживать lock до подтверждения конкретной версии с timeout/recovery. Lock только вокруг socket send проблему не решает. |
| [Queue-edit API недоступен пользователям](https://github.com/music-assistant/server/pull/5589#discussion_r3947567833) | `add_playables_next/last`, `remove_queue_position`, `move_queue_position` вызываются только тестами. Provider `on_source_control` обслуживает play/pause/next/previous/seek/repeat/shuffle. | Для ближайшего merge убрать утверждение о доступном редактировании очереди и исключить неиспользуемые методы из upstream-патча. Полная реализация требует поддерживаемого provider/API/client контракта и отдельного согласования; интерфейс музыкальной очереди MA сам по себе не означает поддержку очереди внешнего AudioSource. |
| [Слишком длинное описание PR](https://github.com/music-assistant/server/pull/5589#discussion_r3947567861) | Thread outdated, но замечание остаётся актуальным: описание по-прежнему состоит из длинных тематических разделов. Версия и breaking-change checkbox уже согласованы. | Несколько предложений о проблеме, короткий список изменений и явная инструкция миграции; подробности — по ссылке на release/spec. Сохранить обязательную структуру upstream template. |

### Воспроизведение двух ошибок

Harness: `/tmp/ynison-pr5589-repro-20261002.py`.
Он использует реальные методы провайдера v4.3.4 и извлечённый без изменений
`StreamsController._wrap_with_audio_source_lifecycle` из зафиксированного
upstream. Audio generator и внешние сервисы заменены управляемыми имитациями.
Это проверка lifecycle и командных сообщений, а не live-аудиотест.

```text
repeat_then_shuffle_without_echo:
  first_repeat = ALL
  second_repeat = NONE
  lost_repeat_update = true

format_restart_through_upstream_lifecycle:
  owner_after_unselected = null
  play_media_calls = 0
  restart_cancelled = true
```

Существующий mixed-format unit test заранее устанавливает ended event и
проверяет coordinator отдельно от core callback; он не воспроизводит весь
selected → generator end → unselected → restart цикл.

## Закрытые обсуждения: что нужно объяснить

Ссылки и статус получены из полного GraphQL списка. Ниже указано направление
ответа, которое автор должен проверить и подтвердить перед публикацией.

| Thread | Ответ автора | Обоснование/следующий шаг |
| --- | --- | --- |
| [3759478057: общий credential source](https://github.com/music-assistant/server/pull/5589#discussion_r3759478057) | Нет | Локальный адаптер читает `owner.get_setup_value`; установленный shared helper 2.0.1 всё ещё читает `owner.config.get_value`. Подмена без адаптации сломает setup-owned credentials. Объяснить выбранную границу; долгосрочный вариант — доработать shared helper и убрать дублирование cache/invalidation из провайдера. |
| [3794988694: ActionUnavailable](https://github.com/music-assistant/server/pull/5589#discussion_r3794988694) | Нет | Core lifecycle сейчас ловит RuntimeError; временное сохранение RuntimeError документировано в коде. Ответить ссылкой на актуальный controller contract и тест отключённого switching. |
| [3794988738: поздняя смена PCM](https://github.com/music-assistant/server/pull/5589#discussion_r3794988738) | Нет | `on_source_selected` не меняет уже объявленный PCM; есть regression `test_on_source_selected_keeps_advertised_pcm_for_actual_consumer`. Объяснить, когда формат выбирается до получения StreamDetails. |
| [3794988763: same-format progress](https://github.com/music-assistant/server/pull/5589#discussion_r3794988763) | Нет | Перед событием используется последнее Ynison progress; `test_same_effective_format_continues_current_session` проверяет это. |
| [3794988796: failed initial launch](https://github.com/music-assistant/server/pull/5589#discussion_r3794988796) | Нет | Success flag/finally очищают target и восстанавливают retryable state; есть тесты ошибки lookup и play_media. |
| [3904467474: неправильный аккаунт](https://github.com/music-assistant/server/pull/5589#discussion_r3904467474) | Нет | `return_unavailable=True` и проверки domain/type фиксируют выбранный instance; указать credential-source regression. |
| [3904467533: transient refresh budget](https://github.com/music-assistant/server/pull/5589#discussion_r3904467533) | Нет | Budget расходуется после успешного refresh или permanent LoginFailed; временная ошибка повторяется после backoff. |
| [3904467585: source repeat/shuffle state](https://github.com/music-assistant/server/pull/5589#discussion_r3904467585) | Нет | `update_source_options` вызывается при выборе источника и активном Ynison state; соответствующие тесты присутствуют. Это отдельная задача от новой гонки outgoing control updates. |
| [3904467642: описание и breaking change](https://github.com/music-assistant/server/pull/5589#discussion_r3904467642) | Нет | v3.4.2→v4.3.4 и migration note теперь указаны, breaking-change checkbox установлен. Отдельная просьба сократить описание всё ещё открыта. |
| [3904467700: lazy logging](https://github.com/music-assistant/server/pull/5589#discussion_r3904467700) | Нет | Logger получает `%s` и positional args, включая reason; прежний eager f-string удалён. |
| [3905041921: initial unclaimed preload](https://github.com/music-assistant/server/pull/5589#discussion_r3905041921) | Есть | Ответ объясняет различие изначально unclaimed source и teardown во время lookup; сохранить и подкрепить regression. |
| [3905041996: single-item repeat-all](https://github.com/music-assistant/server/pull/5589#discussion_r3905041996) | Нет | Same-index wrap возвращает restart; `test_repeat_all_single_item_restarts_without_waiting` проверяет отсутствие ожидания невозможной смены. |
| [3905042048: unexpected refresh callback error](https://github.com/music-assistant/server/pull/5589#discussion_r3905042048) | Есть | Callback programming error больше не поглощается auth-refresh handler; тест подтверждает propagation. Остальные transport-wide catches требуют отдельного анализа. |
| [3905341181: authored queue echo](https://github.com/music-assistant/server/pull/5589#discussion_r3905341181) | Есть | Полностью authored status применяется, normalized heartbeat подавляется; regression подтверждает reset progress. |

## Suppressed comments в review summaries

Они не входят в число четырёх unresolved threads, но содержат дополнительные
технические замечания и требуют проверки/ответа в итоговом авторском комментарии.

- **Legacy setup keys:** reconfigure объединяет setup_data; `player` и
  `publish_name` не входят в очищаемый список. Это подтверждается кодом. Добавить
  очистку legacy identity keys и тест с настоящим merge persistence.
- **Selector без playback-capable players:** наличие любого зарегистрированного
  player не означает наличие option в `create_player_selector`; display/capture
  отфильтровываются. Проверять готовые selector options и выдавать `no_players`.
- **Constructor validation:** LoginFailed и создание credential adapter выполняются
  в `__init__`. Проверить по актуальному provider lifecycle; предпочтительно
  перенести setup validation в `handle_async_init`, тестируя load/reconfigure.
- **Capabilities owner/bridge:** dynamic policy получает capabilities от owner,
  хотя core предоставляет `resolve_output_player`. Отдельно проверить owner с
  активным linked protocol и разные supported rates у owner/consumer; сохранять
  стабильного owner для claim, использовать физический output для format.
- **Bit depth clamp:** автоматическое принятие замечания не обосновано.
  Актуальный realtime путь `_select_audio_source_pcm_format` сохраняет глубину
  прибывающего PCM и ограничивает sample rate; общий encoded-output selector
  ограничивает bit depth отдельно. Нужны тесты обоих путей и ответ со ссылкой
  на правильную ветку core. Менять provider PCM на основании другой ветки нельзя.
- **Несогласованная версия:** историческая часть исправлена до v4.3.4; требование
  краткого описания остаётся.
- **Недоступные queue edits:** совпадает с открытым thread 3947567833.

Ранние suppressed findings об exception cleanup в dynamic transition теперь
покрыты success/finally cleanup; version/source metadata и breaking category
исправлены. Замечание о вынесении shared credential boundary остаётся
архитектурным выбором, требующим объяснения.

## Варианты дальнейшей работы

1. **Довести текущий PR до review — рекомендовано.** Исправить два воспроизведённых
   дефекта и небольшие setup/bridge/lifecycle замечания, добавить регрессии через
   реальный core teardown и delayed echo, исключить недоступный queue-edit scope,
   сократить описание. В каждом из 11 обсуждений оставить ответ с commit/test
   evidence. Обоснованно отклонённые замечания объяснить. Выпустить исправленный
   provider release, синхронизировать штатным workflow, получить свежий review,
   затем вернуть PR из draft. Публикация ответов требует решения автора.
2. **Реализовать весь заявленный функционал.** Дополнительно согласовать queue-edit
   API, schemas и client/UI entrypoints и переработать shared credential helper.
   Это существенно больше текущего provider-only patch; потребуется координация
   с core/клиентами и отдельные companion PRs.
3. **Сократить ближайший upstream scope.** Сначала linked-auth migration,
   обязательный player и стабильный AudioSource lifecycle; dynamic PCM и queue
   editing вынести в последующие PRs. Проще review, но потребуется отдельный
   воспроизводимый release/branch, иначе очередной полный sync вернёт исключённые
   изменения. Копировать частичные правки только в fork нельзя: provider должен
   оставаться источником истины.

Ни один вариант не требует смены Ynison transport library для устранения
найденных гонок: они находятся в MA lifecycle и управлении состоянием.

## Исправление upstream-ahead

Отдельная ранее запрошенная задача завершена:

- [tools PR #154](https://github.com/trudenboy/ma-provider-tools/pull/154) и
  [generated provider PR #178](https://github.com/trudenboy/ma-provider-yandex-ynison/pull/178) merged.
- Проверенный immutable baseline `ef4ba48…` передан в четыре sync jobs; новые
  upstream blobs продолжают блокироваться. Whole-run override не использован.
- Сохранена уже существующая test dependency hass-client через центральный реестр.
- 224 tools tests, pre-commit, tools CI и provider wrapper CI успешны.
- Свежие [integration sync](https://github.com/trudenboy/ma-provider-yandex-ynison/actions/runs/37029786918)
  и [upstream branch sync](https://github.com/trudenboy/ma-provider-yandex-ynison/actions/runs/37029789635)
  успешны с `ack_upstream_ahead=false`. Содержимое release v4.3.4 не изменялось.

### Standards

Независимое review изменения baseline: нарушений документированных standards
и замечаний по code smells не обнаружено.

### Spec

Независимое review изменения baseline: scope и сохранение future upstream guard
соответствуют существующему дизайну; отсутствующих upstream-портов не найдено.
Исправлена неточная формулировка auditdoc: HIGH применяется к stream resolution,
radio prefetch и feedback сохраняют caller priority.
