# WhatsApp Focus Walker (NVDA Add-on) — All-in-One Public Beta

**WhatsApp Focus Walker** is a safe, all-in-one NVDA add-on for the Microsoft Store **WhatsApp Desktop (WebView2)** app. Navigate simply like a website using **Arrow keys, Tab, Enter, Space, Escape, and three easy Space combinations** — combining a **phone-number login pairing code reader** with the best pure-NVDA features from **WhatsAppNG (WhatsApp Desktop accessibility enhancements)**, **WhatsApp Desktop Enhancer**, and **WhatsApp Companion**.

> **Status: Public Beta (`v0.9.0-beta`)** — Automated checks pass on real Windows (`x86` Python 3.11 and `x64` Python 3.13). Share testing feedback in **[GitHub Issues](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/issues/new/choose)**!

---

## Download & Install

1. Go to **[Releases](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases)** and download **`whatsAppFocusWalker-0.9.0.nvda-addon`** (no GitHub login required).
2. Press **Enter** (or double-click) the file in Windows File Explorer.
3. Confirm installation and restart NVDA when prompted.
4. **Automatic Updates:** Once installed, WhatsApp Focus Walker automatically checks GitHub once a day for new releases (including public betas) and notifies you with a one-click **Download & Install** dialog. You can also check anytime with **`Alt + Shift + U`** or **NVDA Menu > Tools > Check for WhatsApp Focus Walker updates**.

**Requirements:** NVDA `2024.1`–`2026.3` (32-bit and 64-bit) and Microsoft Store WhatsApp Desktop (`WhatsApp.exe` / `WhatsApp.Root.exe` / WebView2).

---

## Simple Everyday Controls (No Shortcuts Required)

| Key | In Chat List | Inside a Chat (Messages) |
|---|---|---|
| **Down / Up Arrow** | Next / previous chat | Step through message text, timestamp/status, Play/Pause, Download, seek slider (with position), menu button, checkbox, then next / previous message |
| **Right Arrow** | **Open/enter the selected chat** and land on the **first unread message** (or latest message) — *never focuses "Open context menu"* | Move to next part *(on sliders: seek forward normally)* |
| **Left Arrow** | Normal | Previous part; on part 1, return to chat list *(on sliders: seek backward normally)* |
| **Tab / Shift + Tab** | Chat List → Messages | Messages ↔ Message Input Box *(normal inside menus, dialogs, settings, and edit boxes)* |
| **Enter / Space** | Enter opens the selected chat and jumps straight to the **first unread message** (or latest message) | Activate focused control (Play, Download, Read more, link, button). On plain message text, expands **all** *Read more* sections and opens the full message in a Browse Mode reading window |
| **Applications key / Shift + F10 / Insert + Space** (`NVDA+Space`) | Chat context menu / More options | Message context menu / More options (Reply, Forward, Star, Delete, Download, etc.). *Shift+Enter also opens message menu; Applications/Shift+F10 stays normal in edit boxes* |
| **Ctrl + Space** | Normal | Open **Reactions** emoji picker |
| **Shift + Space** | Normal | **Select / Unselect** message (toggles checkbox directly, or opens menu → *Select*, skipping *Select all*) |
| **Escape** | Normal | Close menus/dialogs/reading windows; from messages, return to chat list |

---

## All-in-One Features (Optional Shortcuts)

| Shortcut | Action |
|---|---|
| `Alt + Shift + U` | **Check for updates now** (also in **NVDA Menu > Tools > Check for WhatsApp Focus Walker updates**; auto-checks daily) |
| `F12` | **Phone-number login code reader:** Reads the 8-character *Link with phone number* pairing code character-by-character and copies it to the clipboard (also mentioned by `F1` on the login screen) |
| `Alt + 3` | Jump to the **first unread message** in the open chat *(from WhatsApp Companion)* |
| `Alt + U` | Jump to the **next unread chat** in the chat list |
| `Ctrl + R` | Expand **all** *Read more* sections (multilingual) and **speak the complete message aloud** *(from WhatsAppNG v1.8.2)* |
| `F3` / `Alt + Enter` | Expand **all** *Read more* sections and open the complete message in a **Browse Mode reading window** *(from WhatsAppNG)* |
| `F4` / `Alt + Shift + R` | Open the entire visible chat in a Browse Mode reading window |
| `Alt + T` | Read the current open chat title *(from WhatsApp Companion)* |
| `Alt + Shift + P` | Toggle **phone number filtering** *(from WhatsApp Desktop Enhancer & WhatsAppNG)* |
| `Alt + Shift + L` | **Repeat last spoken text** aloud *(from WhatsApp Companion)* |
| `Alt + Shift + X` | Open **last spoken text** in a Browse Mode reading window *(from WhatsApp Desktop Enhancer)* |
| `Alt + M` | Safely focus the **Voice Message / Microphone record** button *(press Enter to record)* |
| `Alt + 0` | Close open audio/video player or dismiss promo banner *(from WhatsApp Companion)* |
| `Alt + Shift + C` / `Alt + Shift + V` | Safely focus **Voice Call** / **Video Call** button *(press Enter to dial)* |
| `Alt + Shift + 1`..`6` | Jump to **Chats (1)**, **Status/Updates (2)**, **Communities (3)**, **Channels (4)**, **Calls (5)**, **Meta AI (6)** |
| `NVDA + Shift + Space` / `F5` / `Alt + B` | Toggle NVDA **Browse Mode** inside WhatsApp |
| `F1` | Announce where you are (and visible link code on login screen) |
| `F2` / `Alt + D` | Jump to message input box |
| `F6` / `Alt + 1` | Return to chat list |
| `F7` / `F8` (`Alt + 2`) | Previous / next message part or message |
| `F9` | Activate currently focused part |
| `F10` | Download message file and copy the **actual file** (`CF_HDROP`) to clipboard (`Ctrl + V` to paste) |
| `Ctrl + C` | Copy current message text *(outside edit box with no selection)* |
| `Ctrl + Shift + Enter` | Reactions picker *(alias for `Ctrl + Space`)* |
| `Ctrl + Shift + S` | Select / Unselect message *(alias for `Shift + Space`)* |
| `Ctrl + Shift + H` | Toggle silencing repetitive WhatsApp usage hints |
| `Ctrl + F1` / `Alt + Shift + H` | Open built-in Quick Help window |
| `F11` | Write diagnostic dump to `Documents\whatsapp-focus-dump.txt` *(automatically redacts live pairing codes)* |

Customize any key in **NVDA Menu > Preferences > Input Gestures > WhatsApp Focus Walker**.

---

## Native WhatsApp Desktop Shortcuts (Pass Through Untouched)

- **Chats:** `Ctrl+Shift+U` mark unread, `Ctrl+Shift+M` mute, `Ctrl+Shift+A` archive, `Ctrl+Alt+Shift+P` pin, `Ctrl+]` / `Ctrl+[` next/previous chat, `Ctrl+1..9` jump to chat by position, `Ctrl+Alt+N` new chat, `Ctrl+Shift+N` new group, `Alt+I` chat info, `Alt+S` settings.
- **Search:** `Ctrl+Alt+/` global search, `Ctrl+Shift+F` search in chat, `Alt+K` extended search.
- **Messages:** `Alt+R` reply, `Ctrl+Alt+R` reply privately / reactions, `Ctrl+Alt+D` forward, `Alt+8` star, `Ctrl+Up` edit last message, `Alt+A` attach menu.
- **Voice Notes & Calls:** `Shift+.` / `Shift+,` playback speed up/down, `Ctrl+Alt+Shift+R` start PTT, `Alt+P` pause PTT, `Ctrl+Enter` send PTT, `Ctrl+Alt+M` mute mic, `Ctrl+Alt+V` toggle camera, `Ctrl+Alt+W` end call.

---

## Safety Note & Intentionally Excluded Features

All keys in Chrome, Edge, Firefox, Notepad, File Explorer, and other programs remain **100% untouched**. Features requiring **Windows Administrator rights**, **WebView2 registry policy edits**, or **JavaScript userscript injection** (such as WhatsApp Web Plus CSS themes or injected auto-reading scripts) are intentionally excluded to keep the add-on lightweight and safe.

- **Safe recovery:** Press `Win + R`, run `nvda --disable-addons`.
- **Feedback / Bug Reports:** **[Open a Beta Feedback Issue](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/issues/new/choose)**.

---

## Verification

Every push runs [Windows NVDA Add-on Validation](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/actions) on `windows-latest` with both **Python 3.11 (`x86`)** and **Python 3.13 (`x64`)**: bytecode check, mock unit tests, `configobj` manifest validation, `.nvda-addon` zip integrity, Win32 `DROPFILES` layout, and live `CF_HDROP` clipboard round-trip with Unicode/Hindi filenames.
