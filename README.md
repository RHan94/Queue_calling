# Queue Calling 佇列叫號系統

Queue Calling 是一個以 FastAPI 與原生 JavaScript 打造的即時叫號服務，提供自助取號機、櫃台叫號台以及顯示看板三種互動介面。系統透過 WebSocket 同步佇列狀態，協助現場服務流程順暢進行。

## 功能特色
- FastAPI 後端以協程處理佇列狀態，確保多客戶端操作仍能一致。
- WebSocket 雙向推播：即時同步新號碼、叫號與重設事件。
- 三種角色頁面：`ticket.html`（自助取號）、`caller.html`（櫃台叫號）、`display.html`（大螢幕顯示）。
- 內建櫃台訪問權杖 `CALLER_ACCESS_TOKEN`，可限制叫號與重設權限。
- UI 以繁體中文設計，支援桌機與大型螢幕顯示需求。

## 專案結構
```
Queue_calling/
├─ app/
│  ├─ main.py              # FastAPI 主程式與 WebSocket 邏輯
│  └─ __init__.py
├─ static/
│  ├─ caller.html          # 櫃台叫號介面
│  ├─ display.html         # 大螢幕顯示介面
│  └─ ticket.html          # 自助取號介面
├─ requirements.txt        # Python 相依套件
└─ README.md
```

## 環境需求
- Python 3.10 以上（使用 typing 混合型別與 asyncio）
- Node.js 非必須，前端採用原生 HTML/JS

建議使用虛擬環境隔離依賴。

## 快速開始
1. 建立並啟動虛擬環境：
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate
   ```
2. 安裝依賴套件：
   ```powershell
   pip install -r requirements.txt
   ```
3. （選用）設定櫃台權杖，防止任意瀏覽器叫號：
   ```powershell
   $env:CALLER_ACCESS_TOKEN = "your-secret-token"
   ```
4. 啟動開發伺服器：
   ```powershell
   uvicorn app.main:app --reload --port 8000
   ```
5. 瀏覽器進入 `http://127.0.0.1:8000/`，即可從導覽連結開啟各角色頁面。

> **提示**：正式環境可改用 `uvicorn`/`gunicorn` 搭配 `--host 0.0.0.0` 或部署於 ASGI 服務（如 Uvicorn Workers 的 Gunicorn、Hypercorn）以支援多工作程序。

## 操作流程
- **自助取號 (`static/ticket.html`)**：民眾點擊「取號」後，伺服器會發送新號碼並更新佇列長度。
- **櫃台叫號 (`static/caller.html`)**：服務人員可發號、叫下一位、重設佇列，亦可指定櫃台名稱。若設定 `CALLER_ACCESS_TOKEN`，需輸入正確權杖才能操作。
- **大螢幕顯示 (`static/display.html`)**：即時顯示目前叫號與待叫列表，並在叫號時呈現醒目動畫。

所有頁面透過 `/ws` 維持 WebSocket 連線，收到狀態事件後即時更新介面。

## WebSocket 事件
| Action / Type | 發送方 | 說明 |
| --- | --- | --- |
| `register` (action) | 前端 → 伺服器 | 宣告角色 (`ticket` / `caller` / `display`) 與櫃台名稱或權杖。 |
| `issue_ticket` (action) | 取號機 / 櫃台 | 向佇列新增號碼。伺服器回傳 `ticketIssued` 並廣播新狀態。 |
| `call_next` (action) | 櫃台 | 叫出下一位號碼，並向所有客戶端廣播 `called` 與 `state`。 |
| `reset` (action) | 櫃台 | 清空佇列與號碼，廣播 `reset` 與最新 `state`。 |
| `sync` (action) | 任意角色 | 請求當前佇列快照。伺服器回傳 `state`。 |
| `update_counter` (action) | 櫃台 | 更新櫃台名稱，成功後回傳 `counterUpdated`。 |
| `error` (type) | 伺服器 | 權限不足或佇列為空等狀況。 |

## 客製化建議
- 若需跨機房或多工作程序部署，可將 `QueueState` 改寫為 Redis / 資料庫儲存，以確保狀態一致性。
- 欲支援多語系，可將前端字串抽離成設定檔或以 i18n 函式處理。
- 可加入歷史紀錄、報表 API 或 SMS / LINE Bot 通知，擴充服務體驗。

## 開發捷徑
- 開啟 `uvicorn` 的 `--reload` 參數可自動重新載入程式碼。
- 使用 `python -m pytest` 或自行撰寫測試以驗證佇列流程。
- 前端採純靜態檔案，可直接以 VS Code Live Server、Vite 等工具整合更複雜的前端流程。

歡迎依據場域需求調整，打造適合自身服務流程的叫號系統！
