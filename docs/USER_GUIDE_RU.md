# LM Studio Bridge — руководство пользователя

LM Studio Bridge соединяет ComfyUI с нативным REST API LM Studio. Пакет добавляет восемь узлов для текстовой генерации, работы с изображениями, выбора модели, настройки inference и управления загруженными моделями.

Проект использует локальные модели через `POST /api/v1/chat`. Это не OpenAI-compatible payload и не облачный сервис.

## Что нужно перед началом

- ComfyUI с поддержкой V3 API.
- LM Studio с доступным нативным REST API.
- Python 3.10 или новее в среде ComfyUI.
- Пакеты `requests`, `Pillow` и `numpy` в этой же среде.
- Загруженная LLM; для анализа изображений — модель с поддержкой vision.

Актуальный пакет проверен на ComfyUI 0.47.5, Python 3.13.12 и frontend 1.59.15.

## Установка

### Через ComfyUI Manager

Найдите **LM Studio Bridge** или установите пакет по URL репозитория:

```text
https://github.com/caradat/comfyui-lmstudio-bridge
```

Manager должен ставить зависимости в Python-среду, которая запускает ComfyUI. После установки перезапустите ComfyUI.

### Вручную

Перейдите в каталог `custom_nodes` и клонируйте репозиторий:

```bash
cd /path/to/ComfyUI/custom_nodes
git clone https://github.com/caradat/comfyui-lmstudio-bridge.git comfyui-lmstudio-bridge
```

Для активированной среды ComfyUI:

```bash
python -m pip install -r comfyui-lmstudio-bridge/requirements.txt
```

Для Windows Portable из каталога `custom_nodes`:

```bash
..\..\python_embeded\python.exe -m pip install -r comfyui-lmstudio-bridge\requirements.txt
```

Для ComfyUI Desktop используйте интерпретатор из startup log. Не устанавливайте зависимости только во вложенный `.venv` проекта: ComfyUI не использует его автоматически.

После перезапуска узлы находятся в **Nodes → caradat → LMStudio**.

![Восемь узлов LM Studio Bridge в библиотеке ComfyUI](assets/node-library.png)

## Подготовка LM Studio

1. Запустите LM Studio.
2. Загрузите нужную модель. Для изображений проверьте поддержку vision.
3. Откройте **Developer** и запустите локальный сервер.
4. Проверьте порт; по умолчанию в узлах указан `1234`.
5. Если включена аутентификация, создайте токен в **Server Settings → Manage Tokens**.

Проверить доступность сервера можно командой:

```bash
curl http://localhost:1234/api/v1/models
```

## Быстрый старт с готовым workflow

Откройте в ComfyUI файл:

```text
example_workflows/model-selection-and-chat.json
```

В нём уже соединены четыре узла:

```text
Model Selector → Config (Inference) → Bridge → Preview as Text
```

1. В **Model Selector** укажите host и порт LM Studio.
2. Нажмите кнопку обновления рядом со списком и выберите модель.
3. В **Config (Inference)** задайте параметры генерации. В примере установлены 512 output tokens и отключение reasoning.
4. В **Bridge** повторите тот же host и порт, затем измените prompt.
5. Нажмите **Run**. Ответ появится в **Preview as Text** и в preview самого Bridge.

`Preview as Text` — стандартный узел ComfyUI. Для другого сценария выход `Message` можно подключить к любому совместимому текстовому входу.

![Workflow с выбранной моделью, настройками, Bridge и результатом](assets/workflow-full.png)

### Пустые значения параметров

В Config (Inference) значения `-1` и `-1.0` означают «не отправлять параметр». В Config (Load) `context_length = 0` также означает «использовать настройку LM Studio».

Если `model_key` пуст, Bridge и Load Model используют автоматическое определение: сначала загруженную LLM, затем последнюю успешно загруженную модель, затем первую LLM из каталога.

## Основной узел Bridge

![Основные входы и выходы LM Studio Bridge](assets/bridge-node.png)

### Входы

- `images` — необязательный IMAGE или batch изображений.
- `load_config` — typed load config, передаётся дальше без применения параметров загрузки.
- `inference_config` — модель и sampling-параметры.
- `prompt` — пользовательская инструкция.
- `system_prompt` — системная инструкция.
- `previous_response` — ответ предыдущего Bridge для продолжения сохранённого чата.
- `bypass` — пропускает API и возвращает prompt в `Message`, сохраняя подключённые конфиги.
- `host`, `port`, `timeout_seconds`, `api_token` — параметры подключения.
- `store` — сохранение чата и получение `response_id`; по умолчанию выключено.
- `max_image_dimension` — максимальная длина большей стороны изображения.
- `debug` — диагностические сообщения без токенов и содержимого base64-изображений.

### Выходы

| Выход | Тип | Содержимое |
|---|---|---|
| `Images` | IMAGE | Входные изображения без изменения |
| `Load Config` | LMS_LOAD_CONFIG | Переданный load config |
| `Inference Config` | LMS_INFERENCE_CONFIG | Переданный inference config |
| `Message` | STRING | Текст ответа модели или сообщение об ошибке |
| `Reasoning` | STRING | Reasoning-контент, если модель его вернула |
| `Response` | LMS_RESPONSE | Полный нативный ответ LM Studio |

Если модель не вернула message или reasoning, соответствующая строка остаётся пустой. Служебные фразы не подставляются вместо ответа.

## Работа с изображениями

1. Добавьте **Load Image**.
2. Подключите его `IMAGE` к `Images` на Bridge.
3. Выберите vision-capable модель.
4. Напишите задание, например: «Создай подробный prompt для генерации такого же изображения».
5. Подключите `Message` к **Preview as Text** или к prompt-входу генеративного workflow.

Bridge обрабатывает каждый элемент batch: сохраняет пропорции, уменьшает большую сторону до заданного предела, удаляет полностью непрозрачный alpha-канал и кодирует изображение как оптимизированный PNG data URL.

Если каталог сообщает `vision=false`, узел возвращает понятную ошибку вместо отправки изображения.

## Выбор и явная загрузка модели

**Model Selector** только выбирает ключ и показывает характеристики модели. Он не загружает её.

Для явной загрузки соберите цепочку:

```text
Config (Load) ───────────────→ Load Model
Config (Inference) ──────────→ Load Model
Load Model / Inference Config → Bridge
```

`Load Model` выбирает модель в порядке:

1. `load_config.model_key`;
2. `inference_config.model_key`;
3. автоматическое определение.

Выход `Inference Config` содержит фактически выбранный `model_key`. Статус различает подтверждённую загрузку, принятый но ещё не подтверждённый запрос и ошибку.

Выход Model Selector можно подключить напрямую к `Model Key` в Config (Load) или Config (Inference).

## Продолжение чата

Для одноразового запроса оставьте `store=False` и не подключайте `previous_response`.

Для сохранённого диалога:

1. У первого Bridge включите `store=True`.
2. Подключите его `Response` к `Previous Response` следующего Bridge.
3. Оставьте `store=True`, если следующий ответ также должен получить reusable `response_id`.

Bridge отправляет только идентификатор, начинающийся с `resp_`. История хранится на стороне LM Studio; это отдельный механизм, не связанный с prompt cache движка.

## Выгрузка моделей

**Unload Models** выгружает загруженные instance ID. Это операция с реальным состоянием LM Studio.

- `Data In` / `Data Out` позволяют встроить узел в существующую цепочку.
- `keep_data_model=True` сохраняет модель, только если `Data In` содержит полный Load Config.
- Для выгрузки всех моделей установите `keep_data_model=False`.
- `delay_seconds=0` по умолчанию. Дополнительная пауза нужна только для вашего конкретного сценария освобождения ресурсов.

Перед использованием проверьте, какие модели нужны другим запущенным задачам.

## Токены и HTTPS

Чтобы не сохранять токен в workflow JSON, оставьте поля `api_token` пустыми и задайте переменную в окружении процесса ComfyUI:

```bash
LMSTUDIO_API_TOKEN=<token>
```

Явно введённый widget token имеет приоритет над переменной. Файлы `.env` автоматически не загружаются.
Переменная используется execution-узлами, но веб-запрос списка моделей принимает только токен,
явно указанный в **Model Selector**. Если аутентификация включена, введите токен в этом узле
для обновления каталога даже при заданной `LMSTUDIO_API_TOKEN`.

Для HTTPS reverse proxy на разрешённом host:

```bash
LMSTUDIO_SCHEME=https
```

Проверка сертификата остаётся включённой. Для собственного CA используйте стандартный `REQUESTS_CA_BUNDLE`.

Разрешены только localhost, IPv6 loopback и частные IPv4-сети. HTTP redirects отклоняются. Используйте аутентификацию, если LM Studio доступен другим машинам.

## Все узлы

| Узел | Назначение |
|---|---|
| LM Studio Bridge | Текст и vision-запросы, continuation, typed response |
| LM Studio Config (Inference) | Модель и sampling-параметры |
| LM Studio Config (Load) | Параметры явной загрузки |
| LM Studio Load Model | Загрузка и подтверждение модели |
| LM Studio Unload Models | Выгрузка instances и passthrough |
| LM Studio Model Selector | Выбор модели из живого каталога |
| LM Studio Split Inference Config | Разделение inference config на поля |
| LM Studio Split Load Config | Разделение load config на поля |

## Troubleshooting

| Проблема | Что проверить |
|---|---|
| Не удаётся подключиться | Запущены ли LM Studio и Developer server; совпадают ли host/port |
| Модель не найдена | Обновите Model Selector и выберите существующий ключ |
| Пустой список моделей | Проверьте каталог LM Studio и токен |
| Модель не принимает изображение | Выберите vision-модель или отключите `Images` |
| Таймаут | Увеличьте `timeout_seconds`; проверьте загрузку системы |
| Ошибка 400 | Проверьте model key, reasoning и sampling-параметры |
| Пустой `Message` | Проверьте `Response.output` и лимит output tokens; reasoning может расходовать общий лимит |
| Сохранённая модель недоступна | Выберите модель явно; старый ключ сохраняется для диагностики |

## Ссылки

- [Репозиторий и README](https://github.com/caradat/comfyui-lmstudio-bridge)
- [LM Studio](https://lmstudio.ai/)
- [Нативный REST API LM Studio](https://lmstudio.ai/docs/developer/rest)
- Лицензия: MIT
