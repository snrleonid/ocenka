"""Локальные тесты без отправки писем и сообщений. python -m unittest -v"""
import copy
import os
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import server


class TestSite(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.multiple(server, DB=Path(temp.name)/"db.sqlite3",
            SMTP_USER="test@example.org", SMTP_PASSWORD="test", TOKEN="test", CHAT_ID="123",
            OWNER="", ORIGIN="https://testserver", FULL_TELEGRAM=False))
        self.data = dict(id=os.urandom(16).hex(), name="Тест", phone="+79990000000", city="Москва",
            service="Межевание", contact="MAX", consent=True, comment="Уточнение границ",
            quote=dict(location="Москва", purpose="Регистрация в Росреестре",
                       format="Бумажный оригинал", price=14600, days=11))
        self.mail = self.enterContext(patch.object(server, "send_email"))
        self.chat = self.enterContext(patch.object(server, "send_telegram"))
        self.client = self.enterContext(TestClient(server.app,base_url="https://testserver",headers={"origin":server.ORIGIN}))

    def submit(self):
        return self.client.post("/api/lead", json=self.data)

    def wait_row(self, condition):
        for _ in range(150):
            with closing(server.db()) as con:
                row = con.execute("SELECT * FROM leads WHERE id=?", (self.data["id"],)).fetchone()
            if row and condition(row):
                return row
            time.sleep(.02)
        self.fail("Очередь не обработана")

    def test_delivery_parallel_and_duplicate(self):
        started = threading.Event()
        def smtp(body, key):
            started.set()
            for _ in range(100):
                if self.chat.await_count:
                    return
                time.sleep(.01)
            raise TimeoutError
        async def telegram(client, body, key):
            if not await server.asyncio.to_thread(started.wait, 1):
                raise TimeoutError
        self.mail.side_effect = smtp
        self.chat.side_effect = telegram
        for _ in range(2):
            r = self.submit()
            self.assertEqual(r.status_code, 202)
            self.assertTrue(r.json()["accepted"])
        self.wait_row(lambda row: row["payload"] is None)
        self.mail.assert_called_once()
        self.chat.assert_awaited_once()
        self.assertIn("14600", self.mail.call_args.args[0])
        self.assertIn(self.data["phone"], self.mail.call_args.args[0])
        self.assertNotIn(self.data["phone"], self.chat.await_args.args[1])

    def test_selective_retry(self):
        self.chat.side_effect = [OSError, None]
        self.assertEqual(self.submit().status_code, 202)
        row = self.wait_row(lambda r: r["retry"] > 0)
        self.assertTrue(row["email"] and not row["telegram"] and row["payload"])
        with closing(server.db()) as con, con:
            con.execute("UPDATE leads SET retry=0")
        self.client.portal.call(server.app.state.wake.set)
        self.wait_row(lambda r: r["payload"] is None)
        self.assertEqual(self.chat.await_count, 2)
        self.assertEqual(self.mail.call_count, 1)

    def test_reject(self):
        for key, value in [("consent",False), ("consent",1), ("phone","123"), ("website","bad"),
                           ("comment","a"*801), ("service","bad"), ("name","  ")]:
            data = copy.deepcopy(self.data)
            data[key] = value
            r = self.client.post("/api/lead", json=data)
            self.assertEqual(r.status_code, 422)
            self.assertNotIn(self.data["phone"], r.text)
        self.assertEqual(self.client.post("/api/lead",json=self.data,headers={"origin":"null"}).status_code,403)
        with patch.object(server,"TOKEN",""):
            self.assertEqual(self.submit().status_code,503)
        self.mail.assert_not_called()
        self.chat.assert_not_called()

    def test_simple_form_and_limit(self):
        self.data.update(quote=None, service="Нужна консультация", contact="Звонок")
        for _ in range(6):
            self.assertEqual(self.submit().status_code, 202)
        self.assertEqual(self.submit().status_code, 429)
        self.wait_row(lambda r: r["payload"] is None)

    def test_static(self):
        for url in ["/", "/style.css", "/script.js", "/assets/house.webp"]:
            self.assertEqual(self.client.get(url).status_code,200)
        for url in ["/server.py", "/.env", "/data/leads.sqlite3"]:
            self.assertEqual(self.client.get(url).status_code,404)


    def test_admin_access_and_concurrent_edits(self):
        with patch.object(server,'ADMIN_KEY','t'*48):
            c=self.client
            headers={'origin':'https://testserver','x-ocenka':'admin'}
            c.headers.update(headers)
            self.assertEqual(c.get('/api/admin/cards').status_code,401)
            self.assertEqual(c.post('/api/admin/login',json={'key':'z'*48}).status_code,401)
            r=c.post('/api/admin/login',json={'key':'t'*48})
            self.assertEqual(r.status_code,200)
            self.assertIn("HttpOnly",r.headers["set-cookie"])
            self.assertIn("Secure",r.headers["set-cookie"])
            self.assertEqual(self.submit().status_code,202)
            self.wait_row(lambda r:r['payload'] is None)
            resp=c.get('/api/admin/cards')
            self.assertEqual(resp.headers['cache-control'],'no-store')
            data=resp.json()['items'][0]
            self.assertEqual(data['name'],'Тест')
            url='/api/admin/cards/'+data['id']
            change=dict(stage=3,version=0,note='Контроль',appointment='2027-01-03')
            self.assertEqual(c.patch(url,json=change,headers={'origin':'https://other.invalid'}).status_code,403)
            self.assertEqual(c.patch(url,json=change).status_code,200)
            self.assertEqual(c.patch(url,json=change).status_code,409)
            self.assertEqual(c.get('/api/admin/cards').json()['items'][0]['appointment'],'2027-01-03')
            self.assertEqual(c.post('/api/admin/logout').status_code,200)
            self.assertEqual(c.get('/api/admin/cards').status_code,401)

    def test_controls(self):
        self.data['quote'].update(purpose='Органы опеки',size=48.2,quantity=2,units='м²',
              visit='По документам и фото',urgent=True,land=False,breakdown='Базовая цена × 2 — 8000')
        self.data['service']='Оценка квартир и комнат'
        self.assertEqual(self.submit().status_code,202)
        self.wait_row(lambda r:r['payload'] is None)
        with patch.object(server,"OWNER","987"):
            key=self.data['id']
            with closing(server.db()) as con, con:
                con.execute('UPDATE cards SET message_id=15 WHERE id=?',(key,))
            markup=server.keyboard(server.card_row(key))['inline_keyboard']
            for row in markup:
                for btn in row:
                    if 'callback_data' in btn:self.assertLessEqual(len(btn['callback_data'].encode()),64)
            q={'message':{'chat':{'id':123},'message_id':15},'from':{'id':1},'data':markup[0][1]['callback_data']}
            self.assertEqual(server.callback_action(q),'Нет доступа')
            q['from']['id']=987
            self.assertEqual(server.callback_action(q),'В работе')
            self.assertEqual(server.card_row(key)['stage'],1)
            self.assertIn('изменился',server.callback_action(q))
            with closing(server.db()) as con, con:
                con.execute("UPDATE cards SET created=0")
            server.due()
            self.assertIsNone(server.card_row(key))

    def test_public_pages(self):
        for url in ('/stupino.html','/moscow.html','/admin.html','/report-sample.pdf','/theme.js','/settings.js'):
            self.assertEqual(self.client.get(url).status_code,200)
        for url in ('/api/admin/cards','/data/leads.sqlite3','/deploy/environment.example','/server.py'):
            self.assertIn(self.client.get(url).status_code,(401,404))


class TestTransport(unittest.IsolatedAsyncioTestCase):
    async def test_transports(self):
        with patch.object(server.smtplib,"SMTP_SSL") as smtp, patch.object(server,"SMTP_PASSWORD","test"):
            server.send_email("Проба","123")
            smtp.assert_called_once()
            mail = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
            self.assertEqual(mail["To"],"9168621555@mail.ru")
            self.assertIn("Проба",mail.get_content())
        def reply(request):
            self.assertTrue(request.url.path.endswith("/sendMessage"))
            self.assertIn(b"chat_id", request.content)
            return httpx.Response(200, json={"ok":True,"result":{"message_id":83}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            await server.send_telegram(client,"Проба")


class KeyboardTest(unittest.IsolatedAsyncioTestCase):
    async def test_roundtrip(self):
        import json
        key=os.urandom(16).hex()
        sent=[]
        def reply(request):
            sent.append((request.url.path.split("/")[-1],json.loads(request.content)))
            return httpx.Response(200,json={"ok":True,"result":{"message_id":77}})
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(server,
             DB=Path(tmp)/"test",TOKEN="test",CHAT_ID="11",OWNER="22",ORIGIN="https://testserver"):
            server.initialize()
            server.save(server.Lead(id=key,name="Тест",phone="+79990000000",city="Москва",
                                    service="Межевание",contact="MAX",consent=True))
            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                await server.send_telegram(client,"Тест",key)
                button=sent[0][1]["reply_markup"]["inline_keyboard"][0][1]
                query={"message":{"chat":{"id":11},"message_id":77},"from":{"id":22},"data":button["callback_data"]}
                self.assertEqual(server.callback_action(query),"В работе")
                await server.sync_controls(client)
                self.assertEqual(sent[-1][0],"editMessageReplyMarkup")
                self.assertEqual(sent[-1][1]["reply_markup"]["inline_keyboard"][0][1]["text"],"✓ В работе")


if __name__ == "__main__":
    unittest.main()
