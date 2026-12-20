"""Локальная проверка ID для выделенного бота до запуска службы."""
from getpass import getpass
import httpx

token = getpass("Токен нового бота (ввод скрыт): ").strip()
try:
    api = "https://api.telegram.org/bot" + token + "/getUpdates"
    r = httpx.post(api, json={"allowed_updates":["message"],"timeout":1}, timeout=15, trust_env=False)
    r.raise_for_status()
    found = False
    for item in r.json()["result"]:
        m = item.get("message", {})
        if m.get("text") == "/start" and m["chat"]["type"]=="private":
            print(m["from"].get("username","Без имени пользователя"), "TELEGRAM_CHAT_ID=",m["chat"]["id"]," TELEGRAM_ADMIN_ID=",m["from"]["id"],sep="")
            found = True
    if not found:
        print("Отправьте боту /start в личном чате и снова запустите проверку.")
except (httpx.HTTPError,ValueError,KeyError):
    print("Проверьте токен, доступ к Telegram, отсутствие webhook и других процессов бота.")
