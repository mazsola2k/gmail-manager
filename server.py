"""FastAPI backend server for Gmail Manager Web UI."""

import asyncio
import json
import os
import threading
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

import auth
import gmail_ops
import drive_ops
from googleapiclient.discovery import build


@asynccontextmanager
async def lifespan(app: FastAPI):
    creds = auth.get_credentials()
    if not creds or not creds.valid:
        if not os.path.exists(auth.CREDENTIALS_PATH):
            print("WARNING: credentials.json not found. Place it in the project directory, then restart.")
        else:
            print("No valid token — launching OAuth flow in browser...")
            await asyncio.to_thread(auth.authenticate)
            print("Authentication complete.")
    else:
        print("Authenticated OK.")
    yield


app = FastAPI(title="Gmail Manager", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Auth / service helpers
# ---------------------------------------------------------------------------

def get_service():
    creds = auth.get_credentials()
    if not creds:
        raise RuntimeError("Not authenticated. Run python gmail_manager.py first to authorise.")
    return build("gmail", "v1", credentials=creds)


def get_creds():
    creds = auth.get_credentials()
    if not creds:
        raise RuntimeError("Not authenticated. Run python gmail_manager.py first to authorise.")
    return creds


# ---------------------------------------------------------------------------
# REST endpoints
# ---------------------------------------------------------------------------

@app.get("/api/auth/status")
def auth_status():
    try:
        creds = auth.get_credentials()
        return {"authenticated": creds is not None and creds.valid}
    except Exception:
        return {"authenticated": False}


@app.get("/api/stats")
def get_stats():
    service = get_service()
    creds = get_creds()
    stats = gmail_ops.get_email_stats(service)
    quota = gmail_ops.get_storage_quota(creds)
    return {"stats": stats, "quota": quota}


@app.get("/api/yearly")
def get_yearly():
    creds = get_creds()
    yearly = gmail_ops.get_yearly_breakdown_imap(creds)
    return {"yearly": yearly}


@app.get("/api/year/{year}")
def get_year_stats(year: int):
    creds = get_creds()
    stats = gmail_ops.get_year_category_stats_imap(creds, year)
    quota = gmail_ops.get_storage_quota(creds)
    return {"stats": stats, "quota": quota, "year": year}


@app.get("/api/summary/{category}")
def get_summary(category: str, year: Optional[int] = None, sample: int = 400):
    service = get_service()
    return gmail_ops.summarize_category(service, category, year=year, sample=sample)


@app.get("/api/machine-preview")
def machine_preview(year: Optional[int] = None):
    service = get_service()
    count = gmail_ops.count_machine_mail(service, year)
    # Reuse the summary sampler but force it onto the machine-mail query.
    sample = gmail_ops.summarize_machine_mail(service, year=year, sample=200)
    return {"count": count, "year": year, **sample}


@app.get("/api/drive")
def get_drive(folder_id: Optional[str] = None):
    creds = get_creds()
    tree = drive_ops.DriveTree(creds)
    items = tree.get_children(folder_id)
    quota = gmail_ops.get_storage_quota(creds)
    return {"items": items, "quota": quota}


# ---------------------------------------------------------------------------
# Action models
# ---------------------------------------------------------------------------

class ActionRequest(BaseModel):
    action: str
    year: Optional[int] = None
    days: Optional[int] = None
    folder_id: Optional[str] = None


# ---------------------------------------------------------------------------
# WebSocket action endpoint (streams progress back)
# ---------------------------------------------------------------------------

@app.websocket("/ws/action")
async def ws_action(websocket: WebSocket):
    await websocket.accept()
    try:
        data = await websocket.receive_text()
        req = json.loads(data)
        action = req.get("action", "")
        year = req.get("year")
        days = req.get("days")
        folder_id = req.get("folder_id")

        loop = asyncio.get_event_loop()
        result_holder = {}

        def send_progress(count, total=None):
            asyncio.run_coroutine_threadsafe(
                websocket.send_json({"type": "progress", "count": count, "total": total}),
                loop,
            )

        def run_action():
            try:
                service = get_service()
                creds = get_creds()
                count = 0

                if action == "delete_spam":
                    count = gmail_ops.trash_spam(service, year, send_progress)
                elif action == "trash_promotions":
                    count = gmail_ops.trash_promotions(service, year, send_progress)
                elif action == "trash_social":
                    count = gmail_ops.trash_social(service, year, send_progress)
                elif action == "trash_unread":
                    count = gmail_ops.trash_unread(service, year, send_progress)
                elif action == "trash_inbox":
                    count = gmail_ops.trash_inbox(service, year, send_progress)
                elif action == "trash_sent":
                    count = gmail_ops.trash_sent(service, year, send_progress)
                elif action == "trash_older_than":
                    count = gmail_ops.trash_older_than(service, days or 365, year, send_progress)
                elif action == "trash_large":
                    count = gmail_ops.trash_large_emails(service, 10, year, send_progress)
                elif action == "trash_machine":
                    count = gmail_ops.trash_machine_mail(service, year, send_progress)
                elif action == "empty_trash":
                    count = gmail_ops.permanently_delete_trash(service, year, send_progress)
                elif action == "drive_trash":
                    drive_ops.trash_drive_item(creds, folder_id)
                    count = 1
                elif action == "drive_archive":
                    drive_ops.archive_drive_item(creds, folder_id)
                    count = 1
                else:
                    result_holder["error"] = f"Unknown action: {action}"
                    return

                result_holder["count"] = count
            except Exception as exc:
                result_holder["error"] = str(exc)

        t = threading.Thread(target=run_action)
        t.start()

        while t.is_alive():
            await asyncio.sleep(0.3)

        t.join()

        if "error" in result_holder:
            await websocket.send_json({"type": "error", "message": result_holder["error"]})
        else:
            await websocket.send_json({"type": "done", "count": result_holder.get("count", 0)})

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        try:
            await websocket.send_json({"type": "error", "message": str(exc)})
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Serve the built frontend
# ---------------------------------------------------------------------------

STATIC_DIR = os.path.join(os.path.dirname(__file__), "web", "dist")

if os.path.isdir(STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")

    @app.get("/")
    def serve_index():
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        file_path = os.path.join(STATIC_DIR, full_path)
        if os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8765, reload=True)
