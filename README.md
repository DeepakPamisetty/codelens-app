# CodeLens v3 — AI Code Reviewer (No API Key for Users)

Users open the app in a browser and review code instantly — **no API key, no login, no config required on their end.**

The API key lives only in `backend/.env` on the server.

---

## Project structure

```
codelens_app/
├── backend/
│   ├── main.py          ← FastAPI server (all Claude API calls happen here)
│   ├── requirements.txt
│   ├── .env             ← YOUR API KEY GOES HERE (server-side only)
│   └── codelens.db      ← SQLite DB (auto-created)
├── frontend/
│   └── index.html       ← Full UI (served by FastAPI, calls /api/*)
├── start.sh             ← One-command startup
└── README.md
```

---

## Setup (one time)

### 1. Add your API key
Edit `backend/.env`:
```
ANTHROPIC_API_KEY=sk-ant-your-real-key-here
```
Get a key at https://console.anthropic.com

### 2. Start the server
```bash
chmod +x start.sh
./start.sh
```

### 3. Share with users
Tell them to open: **http://your-server-ip:8000**

That's it. Users never see or touch the API key.

---

## Features

| Feature | Details |
|---|---|
| Monaco editor | VS Code engine, syntax highlighting for 8 languages |
| AI review | Score 1-10, issues with severity, suggestions, positives |
| Diff view | Before/after for every issue and suggestion |
| Auto-fix | Full rewritten snippet with all fixes applied |
| Chat | Follow-up questions about the review, persisted in DB |
| History | All reviews stored in SQLite, sidebar navigation |
| Severity filters | Filter by high/medium/low or category |
| Export | Markdown report or raw JSON download |

## API endpoints

| Method | Path | Description |
|---|---|---|
| POST | /api/review | Submit code for review |
| POST | /api/chat | Follow-up question on a review |
| GET | /api/history | List recent reviews |
| GET | /api/review/{id} | Get full review + chat history |
| DELETE | /api/review/{id} | Delete a review |
| GET | /api/export/{id}?format=markdown\|json | Download review |
| GET | /api/health | Server health check |

## Security note
The `.env` file must never be committed to version control or exposed publicly.
Add it to `.gitignore` if using git:
```
echo "backend/.env" >> .gitignore
echo "backend/codelens.db" >> .gitignore
```
