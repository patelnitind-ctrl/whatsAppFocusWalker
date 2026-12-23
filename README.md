# WhatsApp Focus Walker (NVDA Add-on) — Public Beta

**WhatsApp Focus Walker** makes the Microsoft Store **WhatsApp Desktop (WebView2)** app simple and predictable to use with NVDA — much like navigating a normal website.

You do **not** need to memorize complex shortcut chords. Everything works with **Arrow keys, Tab, Enter, Space, Escape, and three easy Space combinations**. Optional keyboard shortcuts are also included for power users.

> **Status: Public Beta (`v0.6.1-beta`)** — Automated checks pass on real Windows (`x86` Python 3.11 and `x64` Python 3.13). Community testing and feedback on live WhatsApp Desktop setups are warmly welcome!

---

## Download & Install

1. Go to the **[Releases page](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases)** and download **`whatsAppFocusWalker-0.6.1.nvda-addon`** (no GitHub login required).
2. Press **Enter** (or double-click) the downloaded file in Windows File Explorer.
3. Confirm the NVDA installation prompt and restart NVDA when asked.

**Requirements:**
- NVDA `2024.1` – `2026.3` (32-bit and 64-bit supported)
- Microsoft Store **WhatsApp Desktop** (`WhatsApp.exe` / `WhatsApp.Root.exe` / WebView2)

> **Zero interference with other apps:** Every key in Chrome, Edge, Firefox, Notepad, File Explorer, and other programs passes through completely untouched — including WhatsApp Web running in a browser tab.

---

## Simple Everyday Controls (No Shortcuts Required)

| Key | In Chat List | Inside a Chat (Messages) |
|---|---|---|
| **Down / Up Arrow** | Move to next / previous chat | Step through each part of a message (text, timestamp/status, Play/Pause, Download, seek slider with position, menu button, checkbox), then move to the next / previous message |
| **Right Arrow** | Jump into the open chat's messages | Move to the next part of the current message *(on sliders: seek forward normally)* |
| **Left Arrow** | Normal | Move to the previous part; on part 1, return to the chat list *(on sliders: seek backward normally)* |
| **Tab / Shift + Tab** | Chat List → Messages | Messages ↔ Message Input Box *(works normally inside menus, dialogs, settings, and the message box)* |
| **Enter / Space** | Enter opens the selected chat | Activate focused control (Play, Download, Read more, link, button). On plain message text, automatically expands *Read more* (if present) and opens the full message in a Browse Mode reading window |
| **Insert + Space** (`NVDA+Space`) | Open chat context menu / More options | Open message context menu / More options (Reply, Forward, Star, Delete, Download, etc.) |
| **Ctrl + Space** | Normal | Open the **Reactions** emoji picker for the current message |
| **Shift + Space** | Normal | **Select / Unselect** the current message (toggles its checkbox directly, or opens the menu and chooses *Select* automatically, skipping *Select all*) |
| **Escape** | Normal | Close menus, dialogs, or reading windows; inside messages, return to the chat list |

### Easy "Space Key Family"
- **Space** (or Enter): Open / Play / Download / Expand & read full message
- **Shift + Space**: Select / Unselect message
- **Ctrl + Space**: Reactions emoji picker
- **Insert + Space** (`NVDA + Space`): Context Menu / More Options *(also `Shift + Enter` on messages; `Shift + Enter` stays a newline inside the message box)*
- **NVDA + Shift + Space**: Toggle NVDA Browse Mode inside WhatsApp

---

## Optional Shortcuts

All shortcuts below are **completely optional** and work inside WhatsApp Desktop in both Focus Mode and Browse Mode:

| Shortcut | Action |
|---|---|
| `NVDA + Shift + Space` / `F5` / `Alt + B` | Toggle NVDA **Browse Mode** inside WhatsApp *(since `NVDA + Space` opens the Context Menu inside WhatsApp)* |
| `F1` | Announce where you are (window, section, chat, or message part) |
| `F2` / `Alt + D` | Jump to the message input box |
| `F3` / `Ctrl + R` / `Alt + Enter` | Expand *Read more* (if present) and open the current message in a reading window |
| `F4` / `Alt + Shift + R` | Open the entire visible chat in a reading window |
| `F6` / `Alt + 1` | Return to the chat list (focus restored to open/last chat) |
| `F7` / `F8` (`Alt + 2`) | Previous / next message part or message *(from chat list, jumps to the latest message)* |
| `F9` | Activate the currently focused part (Play, Download, Open) |
| `F10` | Download the message's file and copy the **actual file** (`CF_HDROP`) to the clipboard so `Ctrl + V` pastes it into a folder, email, or chat |
| `Ctrl + C` | Copy the current message text to the clipboard *(only outside the edit box with no text selected)* |
| `Ctrl + Shift + Enter` | Open Reactions picker *(optional alias for `Ctrl + Space`)* |
| `Ctrl + Shift + S` | Select / Unselect message *(optional alias for `Shift + Space`)* |
| `Ctrl + Shift + H` | Toggle silencing repetitive WhatsApp usage hints (names, previews, times, and statuses are always preserved) |
| `Ctrl + F1` / `Alt + Shift + H` | Open the built-in Quick Help window |
| `F11` | Write a diagnostic dump to `Documents\whatsapp-focus-dump.txt` |

You can customize any gesture in **NVDA Menu > Preferences > Input Gestures > WhatsApp Focus Walker**.

---

## Browse Mode vs Focus Mode

- **Focus Mode (default):** Use the simple Arrow, Tab, Enter, Space, and Escape controls above.
- **Browse Mode:** Press `NVDA + Shift + Space` or `F5` inside WhatsApp if you prefer standard NVDA Browse Mode. While Browse Mode is active, the add-on steps aside so NVDA handles navigation natively.
- **Other apps:** Outside WhatsApp Desktop, `NVDA + Space` and every other key retain their normal behavior.

---

## Safety & Troubleshooting

- **Safe recovery:** If any add-on ever misbehaves, press `Win + R`, run `nvda --disable-addons`, and disable or remove it in NVDA's Add-on Store.
- **Reporting issues:** Focus the problem message or control in WhatsApp, press **`F11`** to create `Documents\whatsapp-focus-dump.txt`, and attach it to a new issue.
- **File paste note:** After `F10`, `Ctrl + V` pastes the file only in places that accept files (Explorer folders, email composers, chats).
- **Non-blocking & defensive:** All COM/UIA calls are wrapped defensively, list lookups are cached, and menu/expand timers use `core.callLater` instead of blocking NVDA's main thread.

---

## Beta Testing & Feedback

Please test and share your feedback using **[GitHub Issues](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/issues/new/choose)**!

Helpful checklist when testing:
1. Chat list navigation (**Down/Up**, **Enter**, **Right Arrow / Tab** into messages)
2. Message stepping (**Down/Up**, **Left/Right**, **Left** on part 1 back to chat list)
3. Voice notes (Play/Pause with **Enter/Space**, seeking with **Left/Right** on the slider)
4. **Insert + Space** (Context Menu on messages and chats), **Ctrl + Space** (Reactions), **Shift + Space** (Select / Unselect)
5. Long messages (**Enter** auto-expanding *Read more*) and file copy (**F10** → `Ctrl + V`)
6. Normal behavior of keys in browsers/other apps

---

## Verification

Every push runs [Windows NVDA Add-on Validation](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/actions) on `windows-latest` with both **Python 3.11 (`x86`)** and **Python 3.13 (`x64`)**:
- Bytecode compilation (`py_compile`)
- 22 NVDA mock logic tests (`tests/test_addon.py`)
- Real Windows native tests (`tests/test_windows_native.py`): `manifest.ini` parsing via `configobj`, `.nvda-addon` zip integrity, Win32 `DROPFILES` layout (20 bytes + exact offsets), and live `CF_HDROP` clipboard round-trip with Unicode/Hindi filenames.
