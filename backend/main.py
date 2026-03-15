"""
CodeLens Backend — FastAPI
API key lives in .env on the server. Users never see it.
"""

import os, json, re, uuid, io
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional, List
import anthropic
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
if not API_KEY:
    print("⚠  WARNING: ANTHROPIC_API_KEY not set in .env — reviews will fail.")

client = anthropic.Anthropic(api_key=API_KEY) if API_KEY else None

app = FastAPI(title="CodeLens", version="3.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── SQLite history ────────────────────────────────────────────────────────
import sqlite3

DB = Path(__file__).parent / "codelens.db"

def db():
    conn = sqlite3.connect(str(DB))
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS reviews (
            id TEXT PRIMARY KEY, created_at TEXT,
            language TEXT, code TEXT, result JSON, title TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY, review_id TEXT,
            role TEXT, content TEXT, created_at TEXT)""")
        c.commit()

init_db()

# ── Prompts ───────────────────────────────────────────────────────────────
REVIEW_SYSTEM = """You are a senior code reviewer. Return ONLY valid JSON — no markdown fences, no preamble.

Schema:
{
  "summary": "One sentence overall assessment.",
  "score": <integer 1-10>,
  "issues": [
    {
      "severity": "high|medium|low",
      "category": "security|performance|readability|correctness|style",
      "line_start": <number or null>,
      "line_end": <number or null>,
      "title": "Short title (6 words max)",
      "detail": "1-2 sentences only.",
      "original_code": "the problematic fragment (1-3 lines) or null",
      "fixed_code": "the corrected version or null"
    }
  ],
  "suggestions": [
    {
      "category": "performance|readability|maintainability|best-practice",
      "title": "Short title",
      "detail": "1-2 sentences.",
      "before": "code before or null",
      "after": "code after or null"
    }
  ],
  "positives": ["short phrase"],
  "auto_fixed_code": "full rewritten snippet with all fixes applied, or null"
}

Rules: max 5 issues · max 4 suggestions · max 3 positives · 1-2 sentences per detail MAX."""

CHAT_SYSTEM = """You are a helpful code review assistant. Answer follow-up questions concisely (2-4 sentences unless code needed).
Use markdown code blocks for code. Never repeat the full review. Reference specific line numbers when relevant."""

# ── Models ────────────────────────────────────────────────────────────────
class ReviewReq(BaseModel):
    code: str
    language: str

class ChatReq(BaseModel):
    review_id: str
    message: str

# ── Routes ────────────────────────────────────────────────────────────────
@app.post("/api/review")
async def review(req: ReviewReq):
    if not client:
        raise HTTPException(503, "API key not configured on server.")

    code = req.code.strip()
    lang = req.language.lower()
    lines = code.splitlines()

    if not code:
        raise HTTPException(400, "No code provided.")
    if len(lines) > 80:
        raise HTTPException(400, f"Snippet too long: {len(lines)} lines (max 80).")

    numbered = "\n".join(f"{i+1:3}: {l}" for i, l in enumerate(lines))

    try:
        resp = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1800,
            system=REVIEW_SYSTEM,
            messages=[{"role": "user", "content":
                f"Review this {lang} snippet:\n```{lang}\n{numbered}\n```"}]
        )
    except Exception as e:
        raise HTTPException(502, f"Claude API error: {e}")

    raw = resp.content[0].text.strip()
    raw = re.sub(r"^```json\s*|^```\s*|```$", "", raw, flags=re.MULTILINE).strip()

    try:
        result = json.loads(raw)
    except Exception:
        raise HTTPException(502, "Failed to parse Claude response.")

    rid = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    title = (result.get("summary") or "")[:60]

    with db() as c:
        c.execute(
            "INSERT INTO reviews VALUES (?,?,?,?,?,?)",
            (rid, now, lang, code, json.dumps(result), title)
        )
        c.commit()

    return {"review_id": rid, "created_at": now, **result}


@app.post("/api/chat")
async def chat(req: ChatReq):
    if not client:
        raise HTTPException(503, "API key not configured on server.")

    with db() as c:
        row = c.execute("SELECT * FROM reviews WHERE id=?", (req.review_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Review not found.")
        hist = c.execute(
            "SELECT role, content FROM chats WHERE review_id=? ORDER BY created_at",
            (req.review_id,)
        ).fetchall()

    rev = json.loads(row["result"])
    code = row["code"]
    lang = row["language"]

    context = (f"Original {lang} code:\n```{lang}\n{code}\n```\n"
               f"Review summary: {rev.get('summary','')} "
               f"Score: {rev.get('score','?')}/10  "
               f"Issues: {len(rev.get('issues',[]))}")

    msgs = [
        {"role": "user", "content": context},
        {"role": "assistant", "content": "Understood. What's your question?"},
        *[{"role": m["role"], "content": m["content"]} for m in hist],
        {"role": "user", "content": req.message},
    ]

    try:
        resp = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=700,
            system=CHAT_SYSTEM,
            messages=msgs
        )
    except Exception as e:
        raise HTTPException(502, f"Claude API error: {e}")

    reply = resp.content[0].text.strip()
    now = datetime.utcnow().isoformat()

    with db() as c:
        c.execute("INSERT INTO chats VALUES (?,?,?,?,?)",
                  (str(uuid.uuid4()), req.review_id, "user", req.message, now))
        c.execute("INSERT INTO chats VALUES (?,?,?,?,?)",
                  (str(uuid.uuid4()), req.review_id, "assistant", reply, now))
        c.commit()

    return {"reply": reply}


@app.get("/api/history")
async def history(limit: int = 40):
    with db() as c:
        rows = c.execute(
            "SELECT id, created_at, language, title, "
            "json_extract(result,'$.score') as score "
            "FROM reviews ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/review/{rid}")
async def get_review(rid: str):
    with db() as c:
        row = c.execute("SELECT * FROM reviews WHERE id=?", (rid,)).fetchone()
        if not row:
            raise HTTPException(404, "Not found.")
        chats = c.execute(
            "SELECT role, content FROM chats WHERE review_id=? ORDER BY created_at",
            (rid,)
        ).fetchall()
    result = json.loads(row["result"])
    return {
        "review_id": rid,
        "created_at": row["created_at"],
        "language": row["language"],
        "code": row["code"],
        "chat_history": [dict(m) for m in chats],
        **result,
    }


@app.delete("/api/review/{rid}")
async def delete_review(rid: str):
    with db() as c:
        c.execute("DELETE FROM chats WHERE review_id=?", (rid,))
        c.execute("DELETE FROM reviews WHERE id=?", (rid,))
        c.commit()
    return {"deleted": rid}


@app.get("/api/export/{rid}")
async def export_review(rid: str, format: str = "markdown"):
    with db() as c:
        row = c.execute("SELECT * FROM reviews WHERE id=?", (rid,)).fetchone()
        if not row:
            raise HTTPException(404, "Not found.")

    r = json.loads(row["result"])
    lang = row["language"]
    date = row["created_at"][:10]

    if format == "json":
        content = json.dumps(
            {"date": date, "language": lang, "code": row["code"], **r}, indent=2
        )
        media, fname = "application/json", f"codelens-{date}.json"
    else:
        sev = {"high": "🔴", "medium": "🟡", "low": "🔵"}
        md = [f"# CodeLens Review\n",
              f"**Date:** {date}  **Language:** {lang}  **Score:** {r.get('score','-')}/10\n",
              f"> ⚠️ Not a security audit.\n",
              f"## Summary\n{r.get('summary','')}\n"]
        if r.get("positives"):
            md.append("## What's working\n" + "\n".join(f"- ✅ {p}" for p in r["positives"]) + "\n")
        if r.get("issues"):
            md.append("## Issues\n")
            for i in r["issues"]:
                md.append(f"### {sev.get(i.get('severity',''),'🔵')} {i.get('title','')} `{i.get('severity','').upper()}`\n")
                if i.get("line_start"):
                    md.append(f"*Line {i['line_start']}*\n")
                md.append(f"{i.get('detail','')}\n")
                if i.get("original_code") and i.get("fixed_code"):
                    md.append(f"**Before:**\n```{lang}\n{i['original_code']}\n```\n**After:**\n```{lang}\n{i['fixed_code']}\n```\n")
        if r.get("suggestions"):
            md.append("## Suggestions\n")
            for s in r["suggestions"]:
                md.append(f"### → {s.get('title','')}\n{s.get('detail','')}\n")
                if s.get("before") and s.get("after"):
                    md.append(f"**Before:**\n```{lang}\n{s['before']}\n```\n**After:**\n```{lang}\n{s['after']}\n```\n")
        if r.get("auto_fixed_code"):
            md.append(f"## Auto-fixed code\n```{lang}\n{r['auto_fixed_code']}\n```\n")
        md.append(f"\n---\n*Generated by CodeLens · {date}*\n")
        content = "\n".join(md)
        media, fname = "text/markdown", f"codelens-{date}.md"

    return StreamingResponse(
        io.StringIO(content), media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'}
    )


@app.get("/api/health")
async def health():
    return {"status": "ok", "key_configured": bool(API_KEY)}


# ── Serve frontend ────────────────────────────────────────────────────────
frontend = Path(__file__).parent.parent / "frontend"
if frontend.exists():
    app.mount("/", StaticFiles(directory=str(frontend), html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
