import asyncio
import os
from collections import deque
from typing import Dict, List, Optional, TypedDict

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles


class QueueSnapshot(TypedDict):
    currentTicket: Optional[int]
    currentCounter: Optional[str]
    waitingTickets: List[int]
    nextTicketNumber: int


class ClientInfo(TypedDict, total=False):
    role: str
    counter: Optional[str]
    authorized: bool


CALLER_ACCESS_TOKEN = os.getenv("CALLER_ACCESS_TOKEN")


app = FastAPI(title="Queue Server", version="1.1.0")

app.mount("/static", StaticFiles(directory="static"), name="static")


class QueueState:
    def __init__(self) -> None:
        self._next_ticket: int = 1
        self._current_ticket: Optional[int] = None
        self._current_counter: Optional[str] = None
        self._queue: deque[int] = deque()
        self._lock = asyncio.Lock()

    def _snapshot(self) -> QueueSnapshot:
        return {
            "currentTicket": self._current_ticket,
            "currentCounter": self._current_counter,
            "waitingTickets": list(self._queue),
            "nextTicketNumber": self._next_ticket,
        }

    async def issue_ticket(self) -> tuple[int, QueueSnapshot]:
        async with self._lock:
            ticket = self._next_ticket
            self._next_ticket += 1
            self._queue.append(ticket)
            state = self._snapshot()
        return ticket, state

    async def call_next(self, counter: Optional[str]) -> tuple[Optional[int], QueueSnapshot]:
        async with self._lock:
            if not self._queue:
                state = self._snapshot()
                return None, state
            ticket = self._queue.popleft()
            self._current_ticket = ticket
            self._current_counter = counter
            state = self._snapshot()
        return ticket, state

    async def reset(self) -> QueueSnapshot:
        async with self._lock:
            self._next_ticket = 1
            self._current_ticket = None
            self._current_counter = None
            self._queue.clear()
            state = self._snapshot()
        return state

    async def state(self) -> QueueSnapshot:
        async with self._lock:
            return self._snapshot()


class ConnectionManager:
    def __init__(self) -> None:
        self._active: Dict[WebSocket, ClientInfo] = {}

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._active[websocket] = {"role": "client", "authorized": False}

    def set_info(
        self,
        websocket: WebSocket,
        *,
        role: Optional[str] = None,
        counter: Optional[Optional[str]] = None,
        authorized: Optional[bool] = None,
    ) -> ClientInfo:
        info = self._active.get(websocket, {"role": "client", "authorized": False})
        if role is not None:
            info["role"] = role
        if counter is not None:
            info["counter"] = counter or None
        if authorized is not None:
            info["authorized"] = authorized
        self._active[websocket] = info
        return info

    def info(self, websocket: WebSocket) -> Optional[ClientInfo]:
        return self._active.get(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._active.pop(websocket, None)

    async def send(self, websocket: WebSocket, payload: Dict[str, object]) -> None:
        await websocket.send_json(payload)

    async def broadcast(self, payload: Dict[str, object]) -> None:
        stale: List[WebSocket] = []
        for connection in list(self._active.keys()):
            try:
                await connection.send_json(payload)
            except Exception:
                stale.append(connection)
        for connection in stale:
            self.disconnect(connection)


queue_state = QueueState()
manager = ConnectionManager()


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    return HTMLResponse(
        """<!DOCTYPE html><html lang=\"zh-Hant\"><head><meta charset=\"utf-8\" /><title>排隊叫號系統</title><style>body{font-family:\"Microsoft JhengHei\",Arial,Helvetica,sans-serif;margin:2rem;}a{display:inline-block;margin-right:1rem;padding:.5rem 1rem;border:1px solid #555;text-decoration:none;color:#333;border-radius:4px;}a:hover{background:#f3f3f3;}</style></head><body><h1>排隊叫號系統</h1><p>請選擇要開啟的頁面：</p><p><a href=\"/static/display.html\">大廳顯示器</a><a href=\"/static/ticket.html\">取號機</a></p><p style=\"margin-top:2rem;color:#888;font-size:0.9rem;\">櫃台叫號頁面具有保護機制，請依照說明文件的步驟開啟。</p></body></html>"""
    )


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await manager.connect(websocket)
    try:
        await manager.send(websocket, {"type": "state", "payload": await queue_state.state()})
        while True:
            message = await websocket.receive_json()
            action = message.get("action")
            if action == "register":
                role = str(message.get("role", "client"))
                counter_value = message.get("counter")
                counter = str(counter_value).strip() if isinstance(counter_value, str) else None
                token_value = message.get("token")
                token = str(token_value).strip() if isinstance(token_value, str) else ""

                if role == "caller" and CALLER_ACCESS_TOKEN:
                    if token != CALLER_ACCESS_TOKEN:
                        await manager.send(
                            websocket,
                            {"type": "error", "message": "叫號介面需要通行碼，請確認後再試。"},
                        )
                        continue

                authorized = not (role == "caller" and CALLER_ACCESS_TOKEN) or token == CALLER_ACCESS_TOKEN

                info = manager.set_info(
                    websocket,
                    role=role,
                    counter=counter,
                    authorized=authorized,
                )

                await manager.send(
                    websocket,
                    {
                        "type": "registered",
                        "role": info.get("role"),
                        "counter": info.get("counter"),
                        "authorized": info.get("authorized", True),
                    },
                )
            elif action == "update_counter":
                info = manager.info(websocket)
                if not info or info.get("role") != "caller":
                    await manager.send(websocket, {"type": "error", "message": "只有櫃台人員可以更新櫃台名稱。"})
                    continue
                if CALLER_ACCESS_TOKEN and not info.get("authorized", False):
                    await manager.send(websocket, {"type": "error", "message": "請先輸入正確的通行碼。"})
                    continue
                counter_value = message.get("counter")
                counter = str(counter_value).strip() if isinstance(counter_value, str) else None
                info = manager.set_info(websocket, counter=counter)
                await manager.send(
                    websocket,
                    {
                        "type": "counterUpdated",
                        "counter": info.get("counter"),
                    },
                )
            elif action == "issue_ticket":
                ticket, state = await queue_state.issue_ticket()
                await manager.send(websocket, {"type": "ticketIssued", "ticket": ticket})
                await manager.broadcast({"type": "state", "payload": state})
            elif action == "call_next":
                info = manager.info(websocket)
                if not info or info.get("role") != "caller":
                    await manager.send(websocket, {"type": "error", "message": "僅限櫃台人員可以叫號。"})
                    continue
                if CALLER_ACCESS_TOKEN and not info.get("authorized", False):
                    await manager.send(websocket, {"type": "error", "message": "請先輸入正確的通行碼。"})
                    continue

                ticket, state = await queue_state.call_next(info.get("counter"))
                if ticket is None:
                    await manager.send(websocket, {"type": "error", "message": "目前沒有等待中的號碼。"})
                else:
                    await manager.broadcast(
                        {
                            "type": "called",
                            "ticket": ticket,
                            "counter": info.get("counter"),
                        }
                    )
                    await manager.broadcast({"type": "state", "payload": state})
            elif action == "reset":
                info = manager.info(websocket)
                if not info or info.get("role") != "caller":
                    await manager.send(websocket, {"type": "error", "message": "僅限櫃台人員可以重置資料。"})
                    continue
                if CALLER_ACCESS_TOKEN and not info.get("authorized", False):
                    await manager.send(websocket, {"type": "error", "message": "請先輸入正確的通行碼。"})
                    continue
                state = await queue_state.reset()
                await manager.broadcast({"type": "reset"})
                await manager.broadcast({"type": "state", "payload": state})
            elif action == "sync":
                await manager.send(websocket, {"type": "state", "payload": await queue_state.state()})
            else:
                await manager.send(websocket, {"type": "error", "message": "無法辨識的動作。"})
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)


__all__ = ["app"]


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000)
