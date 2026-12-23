# WhatsApp Focus Walker (NVDA Add-on) — All-in-One Public Beta

**WhatsApp Focus Walker** is a safe, all-in-one NVDA add-on for the Microsoft Store **WhatsApp Desktop (WebView2)** app. Navigate effortlessly like a standard website using **Arrow keys, Tab, Enter, Space, Escape, and three easy Space combinations** — plus a **phone-number login pairing code reader** and the best safe accessibility features inspired by **WhatsApp Desktop Enhancer** and **WhatsApp Companion**.

> **Status: Public Beta (`v0.7.0-beta`)** — Automated checks pass on real Windows (`x86` Python 3.11 and `x64` Python 3.13). Testing and feedback are welcome in **[GitHub Issues](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/issues/new/choose)**!

---

## Download & Install

1. Go to **[Releases](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases)** and download **`whatsAppFocusWalker-0.7.0.nvda-addon`** (no GitHub account required).
2. Press **Enter** (or double-click) the file in Windows File Explorer.
3. Confirm the NVDA installation prompt and restart NVDA when asked.

**Requirements:** NVDA `2024.1`–`2026.3` (32-bit and 64-bit) and Microsoft Store WhatsApp Desktop (`WhatsApp.exe` / `WhatsApp.Root.exe` / WebView2).

> **Zero interference with other apps:** Every key in Chrome, Edge, Firefox, Notepad, File Explorer, and other programs passes through completely untouched — including WhatsApp Web in a browser tab.

---

## Simple Everyday Controls (No Shortcuts Required)

| Key | In Chat List | Inside a Chat (Messages) |
|---|---|---|
| **Down / Up Arrow** | Next / previous chat | Step through each part of a message (text, timestamp/status, Play/Pause, Download, seek slider with position, menu button, checkbox), then next / previous message |
| **Right Arrow** | Jump into open chat messages | Move to next part *(on sliders: seek forward normally)* |
| **Left Arrow** | Normal | Move to previous part; on part 1, return to chat list *(on sliders: seek backward normally)* |
| **Tab / Shift + Tab** | Chat List → Messages | Messages ↔ Message Input Box *(normal inside menus, dialogs, settings, and edit boxes)* |
| **Enter / Space** | Enter opens the selected chat | Activate focused control (Play, Download, Read more, link, button). On plain message text, auto-expands *Read more* (if present) and opens the full message in a reading window |
| **Insert + Space** (`NVDA+Space`) | Open chat context menu / More options | Open message context menu / More options (Reply, Forward, Star, Delete, Download, etc.) |
| **Ctrl + Space** | Normal | Open the **Reactions** emoji picker for the current message |
| **Shift + Space** | Normal | **Select / Unselect** the current message (toggles its checkbox directly, or opens the menu and chooses *Select* automatically, skipping *Select all*) |
| **Escape** | Normal | Close menus, dialogs, or reading windows; from messages, return to the chat list |

### Easy "Space Key Family"
- **Space** (or Enter): Open / Play / Download / Expand & read full message
- **Shift + Space**: Select / Unselect message
- **Ctrl + Space**: Reactions emoji picker
- **Insert + Space** (`NVDA + Space`): Context Menu / More Options *(also `Shift + Enter` on messages; newline inside message box)*
- **NVDA + Shift + Space**: Toggle NVDA Browse Mode inside WhatsApp

---

## Login Code Reader & All-in-One Features (Optional)

| Shortcut | Action |
|---|---|
| `F12` | **Phone-number login pairing code reader:** Detects the 8-character code on WhatsApp's *Link with phone number* screen (formatted `ABCD-EFGH` or 8 separate character boxes), reads it clearly character-by-character, and copies it to the clipboard. Also mentioned by `F1` on the login screen. |
| `Alt + T` | Read the current open chat title *(from WhatsApp Companion)* |
| `Alt + Shift + P` | Toggle **phone number filtering** (strips cluttered unsaved international numbers while keeping names, previews, times, and statuses) *(from WhatsApp Desktop Enhancer)* |
| `Alt + Shift + X` | Open the **last spoken add-on text** in a Browse Mode reading window for character/word review *(from WhatsApp Desktop Enhancer)* |
| `Alt + Shift + C` | Safely focus the **Voice Call** button in the current chat *(press Enter to dial — avoids accidental calls)* |
| `Alt + Shift + V` | Safely focus the **Video Call** button in the current chat *(press Enter to dial)* |
| `Alt + Shift + 1` | Jump to **Chats** |
| `Alt + Shift + 2` | Jump to **Status / Updates** *(from WhatsApp Companion)* |
| `Alt + Shift + 3` | Jump to **Communities** *(from WhatsApp Companion)* |
| `Alt + Shift + 4` | Jump to **Channels** *(from WhatsApp Companion)* |
| `Alt + Shift + 5` | Jump to **Calls** |

---

## More Optional Shortcuts

| Shortcut | Action |
|---|---|
| `NVDA + Shift + Space` / `F5` / `Alt + B` | Toggle NVDA **Browse Mode** inside WhatsApp |
| `F1` | Announce where you are (window, section, chat, message part, or visible pairing code) |
| `F2` / `Alt + D` | Jump to message input box |
| `F3` / `Ctrl + R` / `Alt + Enter` | Expand *Read more* and open full message in a reading window |
| `F4` / `Alt + Shift + R` | Open visible chat in a reading window |
| `F6` / `Alt + 1` | Return to chat list |
| `F7` / `F8` (`Alt + 2`) | Previous / next message part or message |
| `F9` | Activate currently focused part (Play, Download, Open) |
| `F10` | Download message file and copy the **actual file** (`CF_HDROP`) to clipboard (`Ctrl + V` to paste) |
| `Ctrl + C` | Copy current message text *(outside edit box with no selection)* |
| `Ctrl + Shift + Enter` | Reactions picker *(optional alias for `Ctrl + Space`)* |
| `Ctrl + Shift + S` | Select / Unselect message *(optional alias for `Shift + Space`)* |
| `Ctrl + Shift + H` | Toggle silencing repetitive WhatsApp usage hints |
| `Ctrl + F1` / `Alt + Shift + H` | Open built-in Quick Help window |
| `F11` | Write diagnostic dump to `Documents\whatsapp-focus-dump.txt` *(never writes raw pairing codes)* |

Customize any gesture in **NVDA Menu > Preferences > Input Gestures > WhatsApp Focus Walker**.

---

## What Is Intentionally Excluded (Safety Note)

This add-on combines all safe, pure-NVDA features without requiring **Administrator rights**, **Windows WebView2 registry policy edits**, or **JavaScript userscript injection**. Features like WhatsApp Web Plus CSS themes, Privacy Mode blur, or injected auto-reading scripts are intentionally skipped so the add-on stays fast, safe, and unlikely to break WhatsApp or NVDA.

---

## Safety & Beta Feedback

- **Safe recovery:** Press `Win + R`, run `nvda --disable-addons`, and disable or remove the add-on in NVDA's Add-on Store.
- **Report feedback/bugs:** **[Open a Beta Feedback Issue](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/issues/new/choose)** with your NVDA version, Windows version, WhatsApp Desktop version, and (if helpful) the `F11` dump (`Documents\whatsapp-focus-dump.txt`, removing any private names/messages first).

---

## Verification

Every push runs [Windows NVDA Add-on Validation](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/actions) on `windows-latest` with both **Python 3.11 (`x86`)** and **Python 3.13 (`x64`)**: bytecode check, mock unit tests, `configobj` manifest validation, `.nvda-addon` zip integrity, Win32 `DROPFILES` layout, and live `CF_HDROP` clipboard round-trip with Unicode/Hindi filenames.
