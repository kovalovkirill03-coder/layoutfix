# layoutfix

Автоисправление текста, набранного не в той раскладке (аналог Punto Switcher) для **Windows, macOS и Linux (Hyprland)**.

`ghbdtn ` → `привет `, `руддщ ` → `hello `, `z nt,z k.,k. ` → `я тебя люблю `

Поддерживаются раскладки: английская (US/ABC), русская, украинская, польская (programmers). Словари: en, ru, uk, pl.

## Как работает
После пробела программа проверяет слово по частотным словарям (для незнакомых слов используется модель буквенных триграмм). Если слово набрано не в той раскладке, она стирает его, печатает правильный вариант и переключает раскладку. Работает локально, ничего не отправляет в сеть.

## Управление
| Клавиша | Действие |
|---|---|
| **Backspace** сразу после исправления | откат, слово добавляется в исключения |
| **Pause** (Win/Linux) · **правый Option, короткое нажатие** (Mac) | вручную перевести последнее слово |
| **Shift + Pause** · **Shift + правый Option** | вкл/выкл |

## Установка

### Windows
Скачай `layoutfix-windows.exe` из [Releases](../../releases) и запусти. Появится иконка в трее (вкл/выкл, настройки, выход).
Для автозапуска положи ярлык в `shell:startup` (Win+R → `shell:startup`).

### macOS
Скачай `layoutfix-macos` из [Releases](../../releases), затем:
```sh
chmod +x layoutfix-macos && xattr -d com.apple.quarantine layoutfix-macos; ./layoutfix-macos
```
Разреши терминалу доступ в «Настройки → Конфиденциальность и безопасность»: **Универсальный доступ** и **Мониторинг ввода**.
Можно запускать и из исходников: `pip3 install pynput && python3 layoutfix.py`.

### Linux (Hyprland)
```sh
git clone https://github.com/kovalovkirill03-coder/layoutfix
cd layoutfix && ./install.sh
```
Нужны `python-evdev`, `wtype`, `hyprctl`, а пользователь должен быть в группе `input`. Программа ставится как сервис `systemctl --user`, лог смотри так: `journalctl --user -u layoutfix -f`.

## Настройка
Файл `config.json` лежит в `%APPDATA%\layoutfix` (Windows), `~/Library/Application Support/layoutfix` (macOS) или `~/.config/layoutfix` (Linux):
```json
{ "exclude_apps": ["keepassxc"], "notify": false, "autoswitch": true, "manual_key": "pause" }
```
- `exclude_apps`: программы, в которых исправление отключено (Windows: имя .exe; macOS: имя приложения; Hyprland: класс окна).
- `manual_key`: `pause`, `ralt_tap` или `f13`.
- `ignore.txt`: слова, которые никогда не исправлять.

Проверка распознавания без запуска: `python3 layoutfix.py test us:ghbdtn ru:руддщ`

## Лицензии
Код распространяется под MIT. Словари в `dicts/` взяты из [hermitdave/FrequencyWords](https://github.com/hermitdave/FrequencyWords) (CC BY-SA 4.0).
