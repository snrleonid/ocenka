"""Приём заявок и очередь уведомлений. Запускать одним процессом Uvicorn."""
from __future__ import annotations

import asyncio
import logging
import os
import smtplib
import sqlite3
import ssl
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

ROOT = Path(__file__).resolve().parent
DB = Path(os.getenv("LEAD_DB", str(ROOT / "data" / "leads.sqlite3")))
MAIL_TO = "9168621555@mail.ru"
SMTP_USER = os.getenv("SMTP_USER", MAIL_TO)
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
FULL_TELEGRAM = os.getenv("TELEGRAM_FULL", "0") == "1"
ORIGIN = os.getenv("SITE_ORIGIN", "").rstrip("/")
RETENTION = 7 * 86400
LOG = logging.getLogger("uvicorn.error")
# Не позволяем библиотеке писать URL с токеном в информационный журнал.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Quote(Payload):
    location: str = Field(min_length=2, max_length=80, pattern=r"^[^\x00-\x1f]+$")
    purpose: Literal["Купля-продажа","Ипотека","Суд","Росвоенипотека","Нотариус и наследство",
                     "Органы опеки","Регистрация в Росреестре","Уточнение границ","Раздел участка",
                     "Объединение участков","Вынос точек","Изменение характеристик здания","Иное"]
    size: float | None = Field(default=None,ge=0.01,le=100000)
    units: Literal["м²","сот."] = "м²"
    quantity: int = Field(default=1,ge=1,le=20)
    visit: str = Field(default="",max_length=60,pattern=r"^[^\x00-\x1f]*$")
    urgent: StrictBool = False
    land: StrictBool = False
    breakdown: str = Field(default="",max_length=490,pattern=r"^[^\x00-\x1f]*$")
    format: Literal["Электронный с ЭЦП", "Бумажный оригинал"]
    price: int = Field(ge=1, le=1_000_000_000)
    days: int = Field(ge=1, le=365)


class Lead(Payload):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    name: str = Field(min_length=1, max_length=70, pattern=r"^[^\x00-\x1f]+$")
    phone: str = Field(pattern=r"^\+7[0-9]{10}$")
    city: str = Field(min_length=1, max_length=90, pattern=r"^[^\x00-\x1f]+$")
    service: Literal["Нужна консультация", "Оценка жилых домов", "Оценка земельных участков",
                     "Оценка квартир и комнат", "Межевание", "Технический план", "Кадастровые работы"]
    contact: Literal["Звонок", "MAX", "Telegram", "WhatsApp"]
    comment: str = Field(default="", max_length=800)
    website: str = Field(default="", max_length=0)
    consent: StrictBool
    quote: Quote | None = None

    @field_validator("consent")
    @classmethod
    def must_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Требуется согласие")
        return value


def db():
    conn = sqlite3.connect(DB, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA secure_delete=ON")
    return conn


def initialize():
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(db()) as conn, conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS leads (
                id TEXT PRIMARY KEY, created INTEGER NOT NULL, payload TEXT,
                email INTEGER DEFAULT 0, telegram INTEGER DEFAULT 0,
                attempts INTEGER DEFAULT 0, retry INTEGER DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS pending ON leads(retry) WHERE payload IS NOT NULL;
        """)
        create_cards(conn)
    DB.chmod(0o600)


def save(lead: Lead):
    with closing(db()) as conn, conn:
        now = int(time.time())
        if conn.execute("SELECT 1 FROM leads WHERE id=?", (lead.id,)).fetchone():
            return
        inserted = conn.execute("INSERT OR IGNORE INTO cards(id,created,data,modified) VALUES(?,?,?,?)",
                                (lead.id,now,lead.model_dump_json(),now))
        if not inserted.rowcount:
            return
        conn.execute("INSERT OR IGNORE INTO leads(id,created,payload) VALUES(?,?,?)",
                     (lead.id, int(time.time()), lead.model_dump_json()))


def due():
    now = int(time.time())
    with closing(db()) as conn, conn:
        conn.execute("DELETE FROM cards WHERE created<=?",(now-CARD_LIFE,))
        expired = conn.execute("SELECT COUNT(*) FROM leads WHERE created <= ? AND payload IS NOT NULL",
                               (now - RETENTION,)).fetchone()[0]
        if expired:
            LOG.error("Истёк срок хранения необработанных заявок: %d", expired)
        conn.execute("DELETE FROM leads WHERE created <= ?", (now - RETENTION,))
        return conn.execute("""SELECT * FROM leads WHERE payload IS NOT NULL AND retry <= ?
                            ORDER BY retry,created LIMIT 6""", (now,)).fetchall()


def number(key: str) -> str:
    return key[:10].upper()


def message(lead: Lead, created: int) -> str:
    stamp = datetime.fromtimestamp(created, timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
    lines = [f"Заявка № {number(lead.id)} · {stamp}", f"Услуга: {lead.service}",
             f"Имя: {lead.name}", f"Телефон: {lead.phone}", f"Город / регион: {lead.city}",
             f"Предпочтительный канал: {lead.contact}"]
    if q := lead.quote:
        lines.extend([f"Расположение объекта: {q.location}", f"Цель: {q.purpose}",
                      f"Документ: {q.format}", "Предварительный расчёт из браузера, требует проверки:",
                      f"от {q.price} руб., рабочих дней: {q.days}"])
        if q.size is not None:
            lines.extend([f"Площадь и количество: {q.size:g} {q.units} × {q.quantity}",q.visit,
                          "Срочно" if q.urgent else "Стандартный срок",
                          "Участок включён" if q.land else "",q.breakdown])
    lines.append("Согласие на обработку данных получено при отправке.")
    if lead.comment:
        lines.extend(["", "Комментарий клиента:", lead.comment])
    return "\n".join(lines)


def send_email(body: str, key: str):
    mail = EmailMessage()
    mail["Subject"] = f"Независимый оценщик — заявка № {number(key)}"
    mail["From"] = SMTP_USER
    mail["To"] = MAIL_TO
    mail.set_content(body)
    with smtplib.SMTP_SSL("smtp.mail.ru", 465, timeout=12, context=ssl.create_default_context()) as client:
        client.login(SMTP_USER, SMTP_PASSWORD)
        client.send_message(mail)


def mark(key: str, channel: str):
    sql = {"email": "UPDATE leads SET email=1 WHERE id=?",
           "telegram": "UPDATE leads SET telegram=1 WHERE id=?"}
    with closing(db()) as conn, conn:
        conn.execute(sql[channel], (key,))
        conn.execute("UPDATE leads SET payload=NULL WHERE id=? AND email=1 AND telegram=1", (key,))


def reschedule(key: str, attempts: int):
    delay = min(3600, 30 * 2 ** min(attempts, 7))
    with closing(db()) as conn, conn:
        conn.execute("UPDATE leads SET attempts=attempts+1,retry=? WHERE id=? AND payload IS NOT NULL",
                     (int(time.time()) + delay, key))


async def dispatch(row, client):
    lead = Lead.model_validate_json(row["payload"])
    body = message(lead, row["created"])
    alert = body if FULL_TELEGRAM else f"Новая заявка № {number(lead.id)}\n{lead.service}\nКонтакты — в почте."

    async def deliver(channel):
        if row[channel]:
            return
        try:
            if channel == "email":
                await asyncio.to_thread(send_email, body, lead.id)
            else:
                await send_telegram(client, alert, lead.id)
            await asyncio.to_thread(mark, lead.id, channel)
            LOG.info("Заявка %s, %s: отправлено", number(lead.id), channel)
        except Exception as exc:
            # Тексты ошибок SMTP и URL Telegram могут содержать конфиденциальные данные.
            LOG.warning("Заявка %s, %s: %s", number(lead.id), channel, type(exc).__name__)

    await asyncio.gather(deliver("email"), deliver("telegram"))
    await asyncio.to_thread(reschedule, lead.id, row["attempts"])


async def worker(app: FastAPI):
    async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
        while not app.state.stopping:
            app.state.wake.clear()
            try:
                rows = await asyncio.to_thread(due)
                if rows:
                    await asyncio.gather(*(dispatch(row, client) for row in rows))
                    continue
            except Exception as exc:
                LOG.error("Ошибка очереди: %s", type(exc).__name__)
            try:
                await asyncio.wait_for(app.state.wake.wait(), timeout=10)
            except asyncio.TimeoutError:
                pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize()
    app.state.sessions={}
    app.state.logins=defaultdict(deque)
    app.state.wake = asyncio.Event()
    app.state.stopping = False
    app.state.visits = defaultdict(deque)
    if not (SMTP_USER and SMTP_PASSWORD and TOKEN and CHAT_ID):
        LOG.warning("Настройте SMTP и Telegram. До настройки POST /api/lead вернёт 503.")
    task = asyncio.create_task(worker(app))
    bot = asyncio.create_task(bot_loop(app)) if TOKEN and CHAT_ID and OWNER else None
    try:
        yield
    finally:
        app.state.stopping = True
        app.state.wake.set()
        if bot:
            bot.cancel()
            await asyncio.gather(bot,return_exceptions=True)
        await task


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Проверьте поля заявки"}, status_code=422)


@app.get("/api/health")
async def health():
    ready = bool(SMTP_USER and SMTP_PASSWORD and TOKEN and CHAT_ID)
    return JSONResponse({"configured": ready}, status_code=200 if ready else 503)


@app.post("/api/lead", status_code=202)
async def receive(request: Request, lead: Lead):
    if ORIGIN and request.headers.get("origin") != ORIGIN:
        raise HTTPException(403, "Источник не разрешён")
    if not (SMTP_USER and SMTP_PASSWORD and TOKEN and CHAT_ID):
        raise HTTPException(503, "Каналы уведомлений не настроены")
    now = time.monotonic()
    visits = request.app.state.visits
    for host in list(visits):
        if not visits[host] or visits[host][-1] <= now - 600:
            del visits[host]
    history = visits[request.client.host if request.client else "local"]
    while history and history[0] <= now - 600:
        history.popleft()
    if len(history) >= 6:
        raise HTTPException(429, "Повторите позже")
    history.append(now)
    try:
        await asyncio.to_thread(save, lead)
    except sqlite3.Error:
        raise HTTPException(503, "Не удалось записать заявку") from None
    request.app.state.wake.set()
    return {"accepted": True, "number": number(lead.id)}


# Администрирование. Одноразовые сессии процесса, карточки хранятся отдельно от очереди.
import secrets
from fastapi import Depends, Response
from datetime import date
import re

ADMIN_KEY = os.getenv("ADMIN_KEY", "")
OWNER = os.getenv("TELEGRAM_ADMIN_ID", "")
STAGES = ("Новая", "В работе", "Связались", "Выезд назначен", "Документы получены", "Выполнена", "Отменена")
CARD_LIFE = 30 * 86400
SESSION_LIFE = 8 * 3600


def create_cards(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS cards (
            id TEXT PRIMARY KEY, created INTEGER NOT NULL, data TEXT NOT NULL,
            stage INTEGER NOT NULL DEFAULT 0, note TEXT DEFAULT '', appointment TEXT DEFAULT '',
            version INTEGER DEFAULT 0, modified INTEGER NOT NULL, actor TEXT DEFAULT 'Сайт',
            message_id INTEGER, synced INTEGER DEFAULT -1
        );
        CREATE INDEX IF NOT EXISTS cards_created ON cards(created);
        CREATE TABLE IF NOT EXISTS bot_state (key TEXT PRIMARY KEY, cursor INTEGER NOT NULL);
    """)
    conn.execute("""INSERT OR IGNORE INTO cards(id,created,data,modified)
                    SELECT id,created,payload,created FROM leads WHERE payload IS NOT NULL""")


def card_row(key):
    with closing(db()) as con:
        return con.execute("SELECT * FROM cards WHERE id=? AND created>?",(key,int(time.time())-CARD_LIFE)).fetchone()


def update_card(key, version, stage, actor, note=None, appointment=None):
    with closing(db()) as con, con:
        result = con.execute("""UPDATE cards SET stage=?, actor=?, modified=?, version=version+1,
              note=coalesce(?,note),appointment=coalesce(?,appointment)
              WHERE id=? AND version=? AND created>?""",
              (stage,actor,int(time.time()),note,appointment,key,version,int(time.time())-CARD_LIFE))
        return result.rowcount == 1


def origin_check(request: Request):
    if (not ORIGIN.startswith("https://") or request.headers.get("origin") != ORIGIN
            or request.headers.get("x-ocenka") != "admin"):
        raise HTTPException(403,"Неверный источник")


def admin(request: Request):
    key = request.cookies.get("__Host-ocenka", "")
    if not ADMIN_KEY or request.app.state.sessions.get(key, 0) <= time.monotonic():
        raise HTTPException(401,"Требуется вход")
    if request.method != "GET":
        origin_check(request)


class Login(Payload):
    key: str = Field(max_length=256)


class Edit(Payload):
    stage: int = Field(ge=0,lt=len(STAGES))
    version: int = Field(ge=0)
    note: str = Field(max_length=1000)
    appointment: str = Field(max_length=10)
    @field_validator("appointment")
    @classmethod
    def check_date(cls, v):
        if v:
            date.fromisoformat(v)
        return v


@app.post("/api/admin/login")
async def login(data: Login, request: Request, response: Response):
    origin_check(request)
    if len(ADMIN_KEY) < 32:
        raise HTTPException(503,"Задайте ADMIN_KEY")
    now = time.monotonic()
    state = request.app.state
    for ip in list(state.logins):
        if not state.logins[ip] or state.logins[ip][-1] <= now-600:
            del state.logins[ip]
    attempts = state.logins[request.client.host if request.client else "local"]
    while attempts and attempts[0] <= now-600:
        attempts.popleft()
    if len(attempts)>=6:
        raise HTTPException(429,"Повторите через 10 минут")
    if not secrets.compare_digest(data.key.encode(),ADMIN_KEY.encode()):
        attempts.append(now)
        raise HTTPException(401,"Проверьте ключ")
    session=secrets.token_urlsafe(36)
    state.sessions={k:v for k,v in state.sessions.items() if v>now}
    state.sessions[session]=now+SESSION_LIFE
    response.set_cookie("__Host-ocenka",session,max_age=SESSION_LIFE,secure=True,httponly=True,samesite="strict",path="/")
    response.headers["Cache-Control"]="no-store"
    return {"ok":True}


@app.post("/api/admin/logout", dependencies=[Depends(admin)])
async def logout(request: Request,response: Response):
    request.app.state.sessions.pop(request.cookies["__Host-ocenka"],None)
    response.delete_cookie("__Host-ocenka",secure=True,httponly=True,samesite="strict")
    return {"ok":True}


@app.get("/api/admin/cards", dependencies=[Depends(admin)])
def cards():
    with closing(db()) as con:
        rows=con.execute("""SELECT c.*, l.telegram,l.email FROM cards c LEFT JOIN leads l ON c.id=l.id
                            WHERE c.created>? ORDER BY c.created DESC""",(int(time.time())-CARD_LIFE,)).fetchall()
    result=[]
    for r in rows:
        data=Lead.model_validate_json(r["data"]).model_dump(exclude={"website","consent"})
        data.update({k:r[k] for k in ("created","stage","note","appointment","version","modified","actor","email","telegram")})
        data["number"]=number(r["id"])
        result.append(data)
    return JSONResponse({"stages":STAGES,"items":result},headers={"Cache-Control":"no-store"})


@app.patch("/api/admin/cards/{key}", dependencies=[Depends(admin)])
def edit_card(key: str, data: Edit):
    if not update_card(key,data.version,data.stage,"Панель",data.note,data.appointment):
        raise HTTPException(409,"Карточка изменилась. Обновите список.")
    return {"ok":True}


def keyboard(row):
    rows=[]
    for n,stage in enumerate(STAGES):
        text=("✓ " if n==row["stage"] else "")+stage
        item={"text":text,"callback_data":f"c:{row['id']}:{row['version']}:{n}"}
        if n%2==0:
            rows.append([])
        rows[-1].append(item)
    if ORIGIN.startswith("https://"):
        rows.append([{"text":"Контакты и дата выезда ↗","url":ORIGIN+"/admin.html#"+row["id"]}])
    return {"inline_keyboard":rows}


async def bot_api(client, method, data):
    r=await client.post(f"https://api.telegram.org/bot{TOKEN}/{method}",json=data)
    r.raise_for_status()
    obj=r.json()
    if not obj.get("ok"):
        raise RuntimeError("Telegram API")
    return obj["result"]


async def send_telegram(client: httpx.AsyncClient, body: str, key=None):
    data={"chat_id":CHAT_ID,"text":body,"link_preview_options":{"is_disabled":True}}
    row=card_row(key) if key and OWNER else None
    if row:
        data["reply_markup"]=keyboard(row)
    result=await bot_api(client,"sendMessage",data)
    if row and isinstance(result,dict) and result.get("message_id"):
        with closing(db()) as con, con:
            con.execute("UPDATE cards SET message_id=?,synced=? WHERE id=?",
                        (result["message_id"],row["version"],key))


def callback_action(query):
    msg=query.get("message") or {}
    if not OWNER or str(query.get("from",{}).get("id"))!=OWNER or str(msg.get("chat",{}).get("id"))!=CHAT_ID:
        return "Нет доступа"
    parsed=re.fullmatch(r"c:([0-9a-f]{32}):([0-9]{1,10}):([0-6])",query.get("data",""))
    if not parsed:
        return "Неизвестная команда"
    key,version,index=parsed.groups()
    row=card_row(key)
    if not row or not row["message_id"] or row["message_id"]!=msg.get("message_id"):
        return "Карточка недоступна"
    if int(version)!=row["version"]:
        return "Статус изменился. Дождитесь обновления кнопок."
    if row["stage"]==int(index):
        return STAGES[int(index)]
    changed=update_card(key,int(version),int(index),"Telegram")
    return STAGES[int(index)] if changed else "Обновите карточку"


async def sync_controls(client):
    with closing(db()) as con:
        rows=con.execute("""SELECT * FROM cards WHERE message_id IS NOT NULL
                            AND synced!=version ORDER BY modified DESC LIMIT 10""").fetchall()
    for row in rows:
        try:
            await bot_api(client,"editMessageReplyMarkup",{"chat_id":CHAT_ID,
                "message_id":row["message_id"],"reply_markup":keyboard(row)})
        except httpx.HTTPStatusError as err:
            if err.response.status_code not in (400,403):
                raise
            LOG.warning("Не удалось обновить кнопки %s. Проверьте сообщение в Telegram.",number(row["id"]))
        with closing(db()) as con, con:
            con.execute("UPDATE cards SET synced=? WHERE id=?",(row["version"],row["id"]))


async def bot_loop(app):
    # Выделенный бот без webhook. Запускать одним процессом.
    key=TOKEN.split(":",1)[0]
    with closing(db()) as con:
        state=con.execute("SELECT cursor FROM bot_state WHERE key=?",(key,)).fetchone()
    offset=state[0] if state else 0
    async with httpx.AsyncClient(timeout=22,trust_env=False) as client:
        while not app.state.stopping:
            try:
                await sync_controls(client)
                updates=await bot_api(client,"getUpdates",{"offset":offset,"timeout":10,"allowed_updates":["callback_query"]})
                for item in updates:
                    if query:=item.get("callback_query"):
                        answer=callback_action(query)
                        try:
                            await bot_api(client,"answerCallbackQuery",{"callback_query_id":query["id"],"text":answer})
                        except httpx.HTTPError:
                            LOG.warning("Не удалось показать ответ на нажатие")
                    offset=item["update_id"]+1
                    with closing(db()) as con, con:
                        con.execute("INSERT OR REPLACE INTO bot_state VALUES(?,?)",(key,offset))
            except Exception as exc:
                LOG.warning("Telegram: %s. Проверьте токен и отсутствие webhook.",type(exc).__name__)
                await asyncio.sleep(10)


# Внешнему клиенту видны только файлы из public, конфигурация и очередь находятся отдельно.
app.mount("/", StaticFiles(directory=ROOT / "public", html=True), name="frontend")
