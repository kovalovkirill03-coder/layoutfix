# layoutfix

Автоисправление текста, набранного не в той раскладке, для **Hyprland / Wayland** (аналог Punto Switcher).

`ghbdtn ` → `привет `, `руддщ ` → `hello `, `z nt,z k.,k. ` → `я тебя люблю `

Поддерживаются раскладки `us`, `ru`, `pl`, `ua` (словари en / ru / uk / pl).

## Как работает
- Читает нажатия клавиш через evdev (нужна группа `input`, root не нужен).
- После пробела проверяет слово по частотным словарям (и по модели буквенных триграмм для незнакомых слов).
- Если слово набрано не в той раскладке, стирает его, печатает правильный вариант через `wtype` и переключает раскладку через `hyprctl`.

## Управление
| Клавиша | Действие |
|---|---|
| **Backspace** сразу после исправления | откат, слово добавляется в исключения |
| **Pause** | вручную перевести последнее/текущее слово |
| `layoutfix-toggle` | вкл/выкл (можно повесить на хоткей) |

## Установка
```sh
git clone https://github.com/kovalovkirill03-coder/layoutfix
cd layoutfix && ./install.sh
```
Зависимости: `python`, `python-evdev`, `wtype`, `hyprctl`, `notify-send`.

## Настройка
`~/.config/layoutfix/config.json`:
```json
{ "exclude_classes": ["keepassxc"], "notify": false, "autoswitch": true }
```
- `exclude_classes`: классы окон, где исправление отключено.
- `notify`: показывать уведомление при каждом исправлении.
- `autoswitch`: переключать ли раскладку после исправления.

`~/.config/layoutfix/ignore.txt`: слова, которые никогда не исправлять (по одному на строку).

Проверка без запуска демона: `python3 layoutfix.py test us:ghbdtn ru:руддщ`

## Лицензии
Код распространяется под MIT. Словари в `dicts/` взяты из [hermitdave/FrequencyWords](https://github.com/hermitdave/FrequencyWords) (CC BY-SA 4.0).
