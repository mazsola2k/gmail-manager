# Gmail Manager — How to Use

Gmail Manager is a terminal TUI (built with Python + Textual) for managing Gmail and Google Drive from the command line.

## Starting the App

```bash
cd /home/mazsola/gmail-manager
python gmail_manager.py
```

First run will open a browser for Google OAuth authorization. After that, `token.json` is cached and subsequent runs start immediately.

## Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `Q` | Quit |
| `R` | Refresh all statistics |
| `Y` | Open full-screen yearly email breakdown |
| `D` | Open full-screen Drive browser |
| `Tab` | Switch focus between email panel (left) and Drive panel (right) |
| `↑ / ↓` | Navigate menu items |
| `Enter` | Select / confirm action |

## Email Cleanup Actions

Select any action from the left-panel action menu and confirm with `Y`:

- **Delete spam** — permanently removes all spam (irreversible)
- **Trash promotions / social / unread / inbox / sent** — moves matching emails to Trash
- **Trash emails older than N days** — prompts for number of days, then trashes matching emails
- **Trash large emails (>10MB)** — finds and trashes emails with large attachments
- **Empty trash** — permanently deletes everything in Trash (irreversible)

### Year-scoped actions

Press `Y` to open the yearly breakdown, select a year, then go back to the action menu — all actions will apply only to that year.

## Google Drive Actions

Press `D` or use the Drive panel on the right:

- **Browse** — navigate folders with `↑/↓` and `Enter`
- **Go up** — navigate to parent folder
- **Trash folder/file** — moves item to Drive Trash
- **Archive folder/file** — moves item into an "Archive" folder at Drive root

Items are shown with size gauge bars and percentage of total storage.

## Setup (first time only)

1. Enable Gmail API and Drive API in [Google Cloud Console](https://console.cloud.google.com/)
2. Create OAuth 2.0 credentials (Desktop app type)
3. Download as `credentials.json` and place in project root
4. Run `pip install -r requirements.txt`
5. Run `python gmail_manager.py` — browser will open for authorization

## Common Tasks

**"How full is my Google storage?"**
→ Storage quota bar is always visible at top of the main screen.

**"I want to free up space fast"**
→ Check the Smart Suggestions panel. Typical order: Delete spam → Trash promotions → Trash large emails → Empty trash.

**"Delete all emails from a specific year"**
→ Press `Y`, select the year, return to action menu, choose the relevant trash action.

**"Find large files on Drive"**
→ Press `D` — items are pre-sorted by size descending.

## File Overview

| File | Purpose |
|------|---------|
| [gmail_manager.py](../gmail_manager.py) | Main TUI app — all UI logic |
| [auth.py](../auth.py) | Google OAuth2 flow |
| [gmail_ops.py](../gmail_ops.py) | Gmail API + IMAP operations |
| [drive_ops.py](../drive_ops.py) | Google Drive API wrapper |
| `credentials.json` | Your OAuth credentials (not in git) |
| `token.json` | Cached auth token (auto-generated) |
