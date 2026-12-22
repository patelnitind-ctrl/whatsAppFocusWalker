# WhatsApp Focus Walker (NVDA Add-on)

Simple website-like navigation for **WhatsApp Desktop (Microsoft Store / WebView2)** with NVDA.

## Simple Controls (no hard shortcuts required)
- **Down / Up Arrow**: Read chat list, or step through message text, Play, Download, seek slider, menu, checkbox, then next/previous message.
- **Right / Left Arrow**: Enter chat or move between message parts; Left on part 1 returns to chat list (sliders seek normally).
- **Tab / Shift+Tab**: Move cleanly between Chat List, Messages, and Message Box.
- **Enter / Space**: Open chat, activate focused button (Play / Download / Read more / link), or auto-expand *Read more* and open full message in a reading window.
- **Insert+Space (`NVDA+Space`)** / `Shift+Enter`: Context Menu / More Options (Reply, Forward, Star, Delete, Download...).
- **Ctrl+Space** / `Ctrl+Shift+Enter`: Reactions emoji list.
- **Shift+Space** / `Ctrl+Shift+S`: Select / Unselect message.
- **Escape**: Close popups/dialogs, or return to Chat List.

## Optional Shortcuts
- `NVDA+Shift+Space` / `F5` / `Alt+B`: Toggle NVDA Browse Mode inside WhatsApp.
- `F1`: Where am I, `F2`/`Alt+D`: Message box, `F3`/`Ctrl+R`/`Alt+Enter`: Full message, `F4`/`Alt+Shift+R`: Full chat, `F6`: Chat list, `F7`/`F8`: Prev/next, `F9`: Activate, `F10`: Copy file to clipboard, `Ctrl+C`: Copy message text, `Ctrl+Shift+H`: Toggle usage hints, `Ctrl+F1`: Help, `F11`: Write diagnostic dump (`Documents\whatsapp-focus-dump.txt`).

## Safety & Verification
- Tested on **GitHub Actions `windows-latest`** with both **Python 3.11 (32-bit x86)** and **Python 3.13 (64-bit x64)** — verifying syntax, `manifest.ini` parsing via `configobj`, `.nvda-addon` zip structure, real Win32 `DROPFILES` layout, live Win32 `CF_HDROP` clipboard round-trip with Unicode paths, and 22 NVDA mock unit tests.
- All plugin code is isolated to WhatsApp Desktop and wrapped defensively so exceptions cannot crash NVDA or affect other apps.
- Live Microsoft Store WhatsApp Desktop UI tree verification still requires testing on a signed-in Windows PC (press `F11` to generate a diagnostic dump if anything behaves unexpectedly).
