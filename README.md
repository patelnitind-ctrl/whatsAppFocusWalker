# WhatsApp Focus Walker (NVDA Add-on) — All-in-One Public Beta

**WhatsApp Focus Walker** is a safe, all-in-one NVDA add-on for the Microsoft Store **WhatsApp Desktop (WebView2)** app. Navigate simply like a website using **Arrow keys, Tab, Enter, Space, Escape, and three easy Space combinations** — combining a **phone-number login pairing code reader** with the best pure-NVDA features from **WhatsAppNG (WhatsApp Desktop accessibility enhancements)**, **WhatsApp Desktop Enhancer**, and **WhatsApp Companion**.

> **Status: Public Beta (`v0.9.13-beta`)** — Automated checks pass on real Windows (`x86` Python 3.11 and `x64` Python 3.13). Share testing feedback in **[GitHub Issues](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/issues/new/choose)**!

---

## Download & Install

1. Go to **[Releases](https://github.com/patelnitind-ctrl/whatsAppFocusWalker/releases)** and download **`whatsAppFocusWalker-0.9.13.nvda-addon`** (no GitHub login required).
2. Press **Enter** (or double-click) the file in Windows File Explorer.
3. Confirm installation and restart NVDA when prompted.
4. **Automatic Updates:** Once installed, WhatsApp Focus Walker automatically checks GitHub when NVDA starts (after 20 seconds) and when the WhatsApp window opens (with a 2-minute safety gap between automatic checks), skips drafts and picks the highest published version, retries transient network errors (`URLError`, timeout, HTTP 5xx) after 2 minutes up to 3 total attempts, notifies each new version once (respecting **Skip This Version**), speaks every manual check outcome (*Checking for updates*, *New version X is available*, *You are up to date*, or the exact network/HTTP error), delays the update dialog safely (`wx.CallLater`, 500 ms), falls back to a Browse Mode message when a modal dialog/popup is already open, and offers one-click **Download & Install**. Manual checks run immediately with no gap via **NVDA Menu > Preferences > Settings > WhatsApp Focus Walker > Check for updates now**, **`Alt + Shift + U`**, **`NVDA + Ctrl + Shift + U`**, or **NVDA Menu > Tools > Check for WhatsApp Focus Walker updates**.

**Requirements:** NVDA `2024.1`–`2026.3` (32-bit and 64-bit) and Microsoft Store WhatsApp Desktop (`WhatsApp.exe` / `WhatsApp.Root.exe` / WebView2).

---

## Settings Panel

Open **NVDA Menu > Preferences > Settings > WhatsApp Focus Walker** (all saved via `config.conf`, keyboard-operable):

- **When WhatsApp opens (also after opening a chat):** *Do nothing* (**default**), *Focus the message edit box*, *Open the full chat*, or *Open the chat at the first unread message* (falls back silently to the message box if no unread message is found).
- **Automatically check for updates:** **On** by default (checks GitHub on NVDA startup and when WhatsApp opens with a 2-minute safety gap; retries transient network errors up to 3 attempts; notifies each new version once and skips versions you chose to skip). When off, checks only on request.
- **Check for updates now** button: matches `Alt + Shift + U`, `NVDA + Ctrl + Shift + U`, and the NVDA Tools menu entry.
- **Show all chats in the chat list:** **On** by default (nothing may filter, hide, or reorder chats).
- **Cache lifetime (seconds):** **5** by default (range `1`–`120`, typed values clamped, applied immediately on save with no restart). The cache remembers the window's structure, and that structure changes when a chat opens or the window changes, so a longer value makes keys faster but leaves the add-on acting on stale structure. When expired or cold, keys never block waiting for a scan: they serve the previous entry immediately and refresh in bounded `~18 ms` `core.callLater` slices (`<= 50 ms` max main-thread slice) in the background. List and row detection handles `Microsoft.UI.Content.DesktopChildSiteBridge` wrappers, `Row` / `DataItem` / `ListItem` roles, `Section` containers, and named children carrying sender and timestamp even when their role is unknown, across any interface language and text direction.
- **Optional Features (ALL default OFF — zero behavior change until you enable them):**
  - **Announce when a chat is closed:** **Off** by default. Speaks `"Chat is now closed"` when `Escape` closes a private chat, group, channel, or community (never when closing a popup or menu).
  - **Call shortcuts (`Ctrl + Alt + A` accept, `Ctrl + Alt + D` decline):** **Off** by default. Guards against accepting while a call is already active, speaks `"No incoming call found."` when none exists, and supports customizable comma-separated button names (default: `Accept, Answer` / `Decline, Reject`).
  - **Announce total unread chats:** **Off** by default. Listens to `event_nameChange` on the chat-list header and speaks count changes (e.g. `"3 unread chats"`) at most once every 2 seconds.
  - **Read album captions:** **Off** by default. Prefixes photo album captions with `"Caption:"` when present; adds nothing extra when there is no caption.
  - **Chat filter (arrow navigation only):** **Off** by default. Choose *All chats* (default), *Private chats only*, *Groups only*, *Channels only*, or *Unread only*. Applies **only** to the add-on's `Down` / `Up` navigation without hiding, limiting, or reordering WhatsApp's own chat list; takes effect immediately on save and works alongside `Alt + Shift + P`.
  - **Store build support (experimental):** **Off** by default. Enables fallback detection for Microsoft Store WhatsApp Desktop builds where controls lack standard `LIST` roles, descriptions, or screen rects: detects same-role sibling containers, scans deeper inside WebView2 / `DesktopChildSiteBridge` / `DOCUMENT` roots, reads labels from child `StaticText` / `TEXT` / `GRAPHIC` / `LINK` descendants (tolerating appended counts/states), maps the 6-item rail by position if labels are missing, uses tree order and non-button descendants when rects/text are absent, and announces a one-time Browse Mode hint (`F5` switches mode) if a shortcut fails. Does **not** alter behavior when off.
- **NVDA Menu > Tools > WhatsApp Focus Walker submenu** (always available, manual only): *Launch WhatsApp (Stable)*, *Launch WhatsApp Beta*, *Force close WhatsApp (Stable)* (confirmation dialog first), and *Force close WhatsApp (Beta)* (confirmation dialog first).

---

## Simple Everyday Controls (No Shortcuts Required)

| Key | In Chat List | Inside a Chat (Messages) |
|---|---|---|
| **Down / Up Arrow** | **Pass straight through** to WhatsApp so every chat (read & unread, including older scrolled-out chats) stays visible and reachable. Never says *"First message"* or *"End of chat messages."* | Only when focus is verifiably inside the open chat's message list: step through message text, timestamp/status, Play/Pause, Download, seek slider, menu button, checkbox, then next / previous message |
| **Right / Left Arrow** | **Pass straight through** — never sends Enter or filter keys, and never triggers the unread filter | Move to next / previous part; Left on part 1 returns to chat list *(on sliders: seek normally)* |
| **Tab / Shift + Tab** | Chat List → Messages | Messages ↔ Message Input Box *(normal inside menus, dialogs, settings, and edit boxes)* |
| **Enter** | **Passes through unchanged** so WhatsApp handles Enter normally *(after a chat opens, focus follows your Settings choice — Do nothing by default)* | **Passes through unchanged** *(use `F3` or `Alt + Enter` to expand Read more & open full message)* |
| **Space** | Passes through unchanged | Activates focused message control (Play, Download, Read more, link, button); passes through on plain text and edit boxes |
| **Applications key / Shift + F10 / Insert + Space** (`NVDA+Space`) | Chat context menu / More options | Message context menu / More options (Reply, Forward, Star, Delete, Download, etc.). *Shift+Enter also opens message menu; Applications/Shift+F10 stays normal in edit boxes* |
| **Ctrl + Space** | Normal | Open **Reactions** emoji picker |
| **Shift + Space** | Normal | **Select / Unselect** message (toggles checkbox directly, or opens menu → *Select*, skipping *Select all*) |
| **Escape** | Normal | Close menus/dialogs/reading windows; from messages, return to chat list |

---

## All-in-One Features (Optional Shortcuts)

| Shortcut | Action |
|---|---|
| `Alt + Shift + U` / `NVDA + Ctrl + Shift + U` | **Check for updates now** (runs immediately with no gap; also in **NVDA Tools menu** and **Settings panel**; auto-checks on startup and when WhatsApp opens) |
| `F3` / `Alt + Enter` | Expand **all** *Read more* sections (multilingual) and open the complete message in a **Browse Mode reading window** *(from WhatsAppNG)* |
| `Ctrl + R` | Expand **all** *Read more* sections (tracked by element key, retried up to 3×) and **speak the complete message aloud** *(falls back to shown text if unexpanded)* |
| `F2` / `Alt + D` | Jump directly to the message input box |
| `F12` | **Phone-number login code reader:** Reads the 8-character *Link with phone number* pairing code character-by-character and copies it to the clipboard (also mentioned by `F1` on the login screen) |
| `Alt + 3` | Jump to the **first unread message** in the open chat *(from WhatsApp Companion)* |
| `Alt + U` | Jump to the **next unread chat** in the chat list *(never filters the list)* |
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
| `F6` / `Alt + 1` | Return to chat list *(verifies focus landed, retries once)* |
| `F7` / `F8` (`Alt + 2`) | Previous / next message part or message |
| `F9` | Activate currently focused part *(for voice messages, verifies playback state change and falls back to screen-center click before saying Playing)* |
| `F10` | Download message file and copy the **actual file** (`CF_HDROP`) to clipboard (`Ctrl + V` to paste) |
| `Ctrl + C` | Copy current message text *(outside edit box with no selection)* |
| `Ctrl + Shift + Enter` | Reactions picker *(alias for `Ctrl + Space`)* |
| `Ctrl + Shift + S` | Select / Unselect message *(alias for `Shift + Space`)* |
| `Ctrl + Shift + H` | Toggle silencing repetitive WhatsApp usage hints |
| `Ctrl + F1` / `Alt + Shift + H` | Open built-in Quick Help window |
| `F11` | Write diagnostic dump to `Documents\whatsapp-focus-dump.txt` *(logs key/scan timings, max slice time, last update check status, cache stats, settings, and redacts live pairing codes)* and, in the background, a full-tree Store diagnostic dump to `Documents\whatsapp-focus-dump-store.txt` *(window header, full subtree up to depth 15 / 6000 nodes with paths and rects, scan stats, section/call lookup diagnostics, rect counts, and pairing-code redaction)* |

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
