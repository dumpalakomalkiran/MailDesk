import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from urllib.parse import urlencode
from urllib.request import Request
from urllib.error import HTTPError
import app
import engine as e

class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp_path=Path.cwd() / ("mailtest-"+__import__("uuid").uuid4().hex)
        tmp_path.mkdir()
        self.addCleanup(tmp_path.rmdir)
        self.addCleanup((tmp_path/"mail.sqlite").unlink, missing_ok=True)

        self.data=patch.object(e,"DATA",tmp_path)
        self.data.start()
        self.addCleanup(self.data.stop)
        e.init()
        app.samples()
    def row(self):
        with e.db() as c:
            return dict(c.execute("SELECT * FROM cards WHERE k=1").fetchone())
    def fields(self,op):
        return dict(k="1",rev=str(self.row()["rev"]),body="I can review the scope tomorrow.",op=op,all="1")
    def test_reply_all(self):
        r=self.row()
        self.assertEqual(app.recipients(json.loads(r["mail"]),r["account"],True),("alex@example.org","team@example.org"))
    def test_worker_dedup(self):
        def fake(a,path):
            if path=="profile": return {"historyId":"92"}
            if path.startswith("history"): return {"history":[{"messagesAdded":[{"message":{"id":"x","threadId":"t"}}]}]}
            return {"messages":[{"id":"x","threadId":"t"}]}
        with patch.object(e,"gmail",side_effect=fake):
            e.sync("a",None)
            e.sync("a","91")
        with e.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM jobs").fetchone()[0],1)
    def test_only_approved_sends(self):
        with patch.object(app,"DEMO",False),patch.object(e,"gmail",side_effect=[{"messages":[{"id":"1"}]},{"id":"sent"}]) as g:
            app.edit(self.fields("save"),[])
            self.assertEqual(g.call_count,0)
            fields=self.fields("send")
            app.edit(fields,[("notes.txt",b"test")])
            self.assertEqual(g.call_args.args[1],"messages/send")
            self.assertEqual(self.row()["state"],"sent")
            with self.assertRaises(ValueError): app.edit(fields,[])
            self.assertEqual(g.call_count,2)
    def test_newer_thread_preserves_edit(self):
        with patch.object(app,"DEMO",False),patch.object(e,"gmail",return_value={"messages":[{"id":"2"}]}) as g:
            with self.assertRaises(ValueError): app.edit(self.fields("send"),[])
            self.assertEqual(g.call_count,1)
            self.assertEqual(self.row()["state"],"stale")
            self.assertIn("tomorrow",self.row()["body"])
    def test_uncertain_delivery(self):
        with patch.object(app,"DEMO",False),patch.object(e,"gmail",side_effect=[{"messages":[{"id":"1"}]},TimeoutError()]):
            with self.assertRaises(ValueError): app.edit(self.fields("send"),[])
            self.assertEqual(self.row()["state"],"verify")
            with self.assertRaises(ValueError): app.edit(self.fields("send"),[])
    def test_windows_protection(self):
        secret=b"sample-token"
        wrapped=e.protect(secret)
        self.assertNotEqual(secret,wrapped)
        self.assertEqual(e.protect(wrapped,True),secret)
    def test_browser_routes(self):
        server=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
        port=server.server_port
        origin=f"http://127.0.0.1:{port}"
        with patch.object(app,"PORT",port),patch.object(app,"ORIGIN",origin),patch.object(app,"DEMO",True):
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                for path,text in [("/","Review queue"),("/review?k=1","Approve &amp; send"),("/setup","Sample inbox")]:
                    with urlopen(origin+path) as r:
                        self.assertIn(text,r.read().decode())
                data=urlencode({**self.fields("send"),"csrf":app.csrf}).encode()
                with self.assertRaises(HTTPError):
                    urlopen(Request(origin+"/edit",data=data,headers={"Origin":"https://example.org"}))
                with urlopen(Request(origin+"/edit",data=data,headers={"Origin":origin})) as r:
                    self.assertEqual(r.status,200)
                self.assertEqual(self.row()["state"],"sent")
            finally:
                server.shutdown()
                server.server_close()

if __name__=="__main__":
    unittest.main()


