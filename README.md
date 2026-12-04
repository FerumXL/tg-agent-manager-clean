# TG Agent Manager

Настольная программа для Windows: ИИ-агент, который отвечает в Telegram от вашего аккаунта, пока вас нет. Работает на локальной модели (Ollama) и, если вы сами включите, на облачной модели через OpenAI-совместимый адрес. Каждое сообщение агента подписано, человеком он себя не называет.

> Версия кода: 3.0.1. Лицензия MIT.

## Что умеет
- Отвечает в выбранных чатах, когда его зовут по имени или отвечают на ваше сообщение. Режимы «Спрашивать меня» (черновики на одобрение) и «Отвечать сам».
- Защита от чужих команд и уловок: чужой текст считается данными, а не командами. Перед отправкой проверяются секреты, деньги, встречи и личное; подозрительное уходит вам в «Избранное».
- Пульт из Telegram (`/status`, `/off`, `/д`, `/ping` и др.) и команды обычным языком («Агент замолчи»).
- Черновики, напоминания, шаблоны, сводки, распознавание голосовых (по желанию), текст с картинок.
- Обучение на ваших оценках (`/good`, `/bad`, `/fix`): образцы и правила, без дообучения весов.
- Надёжность: запасная местная модель при сбое облака, сторож-перезапуск, проверка «агент слышит Telegram».

## Как устроено
Кратко: `app.py` — окно (PySide6 + qasync), `agent_core.py` — агент на Telethon, `guard.py` — защита, `features.py` — настройки и журналы. Подробнее: [docs/architecture.md](docs/architecture.md), команды: [docs/commands.md](docs/commands.md).

## Установка из исходников
Нужны Windows 10/11 и Python 3.12+ (проверялось на 3.14).
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```
Распознавание голосовых (faster-whisper и др.) необязательно; без этих пакетов программа работает, голосовые просто не расшифровываются.

Для местной модели установите [Ollama](https://ollama.com) и скачайте модель (например, `ollama pull qwen3.5:4b`).

## Ключи и настройки
Ключей в репозитории нет. При первом запуске мастер попросит:
- `api_id` и `api_hash` вашего приложения Telegram (берутся на my.telegram.org, раздел API development tools);
- вход по номеру и коду (код приходит в Telegram; программа хранит сессию только у вас);
- по желанию — адрес, ключ и модель облака (любой OpenAI-совместимый сервис).

Настройки лежат в `%APPDATA%\TGAgentManager\` (`settings.json`, `features.json`), секреты шифруются средствами Windows (DPAPI). Примеры со значениями по умолчанию: `settings.example.json`, `features.example.json`. Имя агента, подпись и владельцев пульта задайте в программе.

## Сборка exe
```
pip install pyinstaller
pyinstaller TGAgentManager.spec
```
Готовая папка — `dist\TGAgentManager`.

## Тесты
Тесты работают на подставном Telegram и подставном облаке, в сеть ничего не отправляют, настоящие настройки не трогают (APPDATA подменяется на временную папку). Нужен bash (например, Git Bash).
```
bash tests/run.sh t32.py      # один тест
bash tests/all.sh             # всё (~20 минут)
```

## Ограничения
- Только Windows (DPAPI, сторож процесса, горячая клавиша паники).
- Маленькие местные модели ошибаются чаще; спорное агент отдаёт вам черновиком.
- «Отвечать сам» включается только в окне программы, не командой из Telegram.

## Важно: правила Telegram и ответственность
Программа работает от вашего личного аккаунта через MTProto (Telethon). Автоматизация личных аккаунтов может нарушать [условия использования Telegram](https://telegram.org/tos) и приводить к ограничениям аккаунта. Вы сами отвечаете за то, что агент пишет от вашего имени, за предупреждение собеседников и за соблюдение законов о персональных данных. Не включайте отправку переписки в облако без согласия людей в этих чатах.

---

## English (short)
TG Agent Manager is a Windows desktop app that runs an AI agent replying in Telegram on your behalf (local Ollama model, optionally an OpenAI-compatible cloud API). Every agent message is signed; it never claims to be human. Includes prompt-injection guard, Telegram remote control commands, drafts/approval mode, local learning from your ratings, and self-healing (cloud→local fallback, watchdog restart).

Install: `pip install -r requirements.txt`, run `python app.py`, enter your own Telegram `api_id`/`api_hash` (my.telegram.org) in the setup wizard. Build: `pyinstaller TGAgentManager.spec`. Tests (offline, fake Telegram): `bash tests/all.sh`.

Automating a personal Telegram account may violate Telegram's Terms of Service; you are responsible for what the agent sends. MIT license.
