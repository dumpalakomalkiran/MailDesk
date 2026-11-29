import base64
import hashlib
import html
import json
import secrets
import sys
import threading
import time
import webbrowser
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses, make_msgid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit
import engine as e

DEMO="--demo" in sys.argv
PORT=8766 if DEMO else 8765
ORIGIN=f"http://127.0.0.1:{PORT}"
csrf=secrets.token_urlsafe(32)
auth={}
H=lambda value:html.escape(str(value),quote=True)

def recipients(mail,account,all_users):
    first=mail["Reply-To"] or mail["From"]
    seen={account.lower()}
    def unique(values):
        result=[]
        for _,address in getaddresses(values):
            if address and address.lower() not in seen:
                seen.add(address.lower())
                result.append(address)
        return ", ".join(result)
    to=unique([first]+([mail["To"]] if all_users else []))
    return to,unique([mail["Cc"]]) if all_users else ""

def form(action,content,fields=None,multipart=False):
    hidden={"csrf":csrf,**(fields or {})}
    inputs="".join(f'<input type="hidden" name="{H(k)}" value="{H(v)}">' for k,v in hidden.items())
    enc=' enctype="multipart/form-data"' if multipart else ''
    return f'<form method="post" action="/{action}"{enc}>{inputs}{content}</form>'

def page(title,content):
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{H(title)} · MailDesk</title><link rel="stylesheet" href="/style.css"><body><header><div class="brand">MailDesk</div>
<nav><a href="/">Review queue</a><a href="/setup">Accounts &amp; setup</a></nav></header><main>{content}</main></body></html>'''

def queue():
    with e.db() as c:
        rows=c.execute("SELECT * FROM cards WHERE state IN ('ready','action','verify','stale') AND until<=? ORDER BY k DESC",(time.time(),)).fetchall()
        count=c.execute("SELECT COUNT(*) FROM jobs WHERE state='pending'").fetchone()[0]
    entries=[]
    for r in rows:
        m=json.loads(r["mail"])
        entries.append(f'<a class="item" href="/review?k={r["k"]}"><span class="tag">{H(r["state"].upper())}</span><div><strong>{H(m["Subject"] or "(no subject)")}</strong><small>{H(m["From"])} → {H(r["account"])}</small></div><span>Review →</span></a>')
    status="Sample inbox · sends are simulated" if DEMO else e.message
    check="" if DEMO else form("sync","<button>Check now</button>")
    return page("Review queue",f'<section class="top"><div><small>{H(status)}</small><h1>Review queue</h1></div>{check}</section><p>{len(rows)} to review · {count} awaiting processing</p>'+("".join(entries) or '<section class="panel">Your queue is clear. <a href="/setup">Account setup</a></section>'))

def review(k,all_users=False):
    with e.db() as c:
        r=c.execute("SELECT * FROM cards WHERE k=?",(k,)).fetchone()
    if not r:
        raise ValueError("Message unavailable")
    m=json.loads(r["mail"])
    to,cc=recipients(m,r["account"],all_users)
    fields={"k":k,"rev":r["rev"],"all":int(all_users)}
    def details(pairs):
        return "<dl>"+"".join(f"<dt>{H(k)}</dt><dd>{H(v)}</dd>" for k,v in pairs if v)+"</dl>"
    source=details([(key,m[key]) for key in ("From","Reply-To","To","Cc","Date")]+[("Files",", ".join(m["files"]))])
    usage=m.get("usage",{})
    stats=f'<small>{usage.get("input",0)} input tokens · {usage.get("output",0)} output tokens · {usage.get("seconds",0)} s</small>' if usage else ""
    frozen=r["state"] not in ("action","ready")
    send="" if frozen else '<button class="primary" name="op" value="send">Approve &amp; send</button>'
    controls=form("edit",f'''<label for="body">Reply text</label><textarea id="body" name="body">{H(r["body"])}</textarea>
<label for="files">Attach files when sending (10 MB total)</label><input id="files" name="files" type="file" multiple>
<div class="buttons">{send}<button name="op" value="save">Save text</button>
<button name="op" value="toggle">{"Reply" if all_users else "Reply all"}</button><button name="op" value="snooze">Snooze 1 hour</button><button name="op" value="dismiss">Dismiss</button></div>''',fields,True)
    subject=m["Subject"]
    return page(subject,f'''<a href="/">← Review queue</a><h1>{H(subject)}</h1><p>{H(r["reason"])} · {H(r["state"])}</p>
<div class="grid"><section class="panel"><h2>Received email</h2>{source}<pre>{H(m["body"])}</pre>
<details><summary>Earlier conversation</summary><pre>{H(m["history"] or "No earlier messages in context.")}</pre></details></section>
<section class="panel"><h2>Your reply</h2>{details([("From",r["account"]),("To",to),("Cc",cc),("Subject",reply_subject(subject))])}
{stats}{controls}</section></div>''')

def reply_subject(s):
    return s if s.lower().startswith("re:") else "Re: "+s

def edit(f,files):
    k,rev,op,body=int(f["k"]),int(f["rev"]),f["op"],f["body"]
    all_users=f.get("all")=="1"
    link=f"/review?k={k}&all={int(all_users)}"
    if op not in ("save","dismiss","snooze","toggle","send"):
        raise ValueError("Unknown action")
    if files and op!="send":
        raise ValueError("Attachments are added at send time. Go back and remove them before saving text.")
    with e.db() as c:
        c.execute("BEGIN IMMEDIATE")
        r=c.execute("SELECT * FROM cards WHERE k=?",(k,)).fetchone()
        if not r or r["rev"]!=rev or r["state"] in ("sending","sent","dismissed"):
            raise ValueError("This review has changed. Reload the queue before continuing.")
        if op!="send":
            state="dismissed" if op=="dismiss" else r["state"]
            c.execute("UPDATE cards SET body=?,state=?,until=?,rev=rev+1 WHERE k=?",(body,state,time.time()+3600 if op=="snooze" else 0,k))
            return (f"/review?k={k}&all={int(not all_users)}" if op=="toggle" else link) if op in ("toggle","save") else "/"
        if r["state"] not in ("ready","action") or not body.strip() or "[fill in" in body.lower():
            raise ValueError("Review the thread and complete the reply before sending.")
        m=json.loads(r["mail"])
        to,cc=recipients(m,r["account"],all_users)
        if not to:
            raise ValueError("No reply recipient")
        msg=EmailMessage()
        msg["From"],msg["To"],msg["Subject"]=r["account"],to,reply_subject(m["Subject"])
        if cc:
            msg["Cc"]=cc
        if m["Message-ID"]:
            msg["In-Reply-To"]=m["Message-ID"]
            msg["References"]=(m["References"]+" "+m["Message-ID"]).strip()
        msg["Message-ID"]=make_msgid()
        msg.set_content(body)
        for name,content in files:
            msg.add_attachment(content,maintype="application",subtype="octet-stream",filename=name)
        raw=base64.urlsafe_b64encode(msg.as_bytes(policy=policy.SMTP)).decode()
        c.execute("UPDATE cards SET body=?,rev=rev+1,state='sending' WHERE k=?",(body,k))
    state="sent"
    reason="Simulated send" if DEMO else "Sent"
    try:
        if not DEMO:
            state="ready"
            latest=e.gmail(r["account"],"threads/"+r["thread"]+"?format=metadata")["messages"][-1]
            if latest["id"]!=r["id"]:
                state="stale"
                raise ValueError("The Gmail thread changed. Your edits are saved. Check the latest message.")
            state="verify"
            e.gmail(r["account"],"messages/send",{"threadId":r["thread"],"raw":raw})
            state="sent"
    except Exception as exc:
        reason="Check Gmail Sent before taking further action." if state=="verify" else str(exc)
        raise ValueError(reason) from exc
    finally:
        with e.db() as c:
            c.execute("UPDATE cards SET state=?,reason=?,rev=rev+1 WHERE k=?",(state,reason,k))
    return "/"

def setup():
    with e.db() as c:
        addresses=[r[0] for r in c.execute("SELECT email FROM accounts ORDER BY email")]
    if DEMO:
        return page("Sample mode","<h1>Sample inbox</h1><p>Open Start MailDesk.cmd for live account setup.</p>")
    imported=(e.DATA/"client.json").is_file()
    imp=form("import",'<label>Google Desktop client JSON <input type="file" accept=".json" name="files" required></label><button>Import client</button>',multipart=True)
    connect=form("connect","<button class='primary'>Connect a Gmail account</button>") if imported else ""
    return page("Setup",f'''<h1>Accounts &amp; setup</h1><section class="panel"><h2>Local model</h2>
<p>Run Install model.cmd once. Keep Ollama running for drafting.</p>
<h2>Google connection</h2><p>Enable the Gmail API in your Google Cloud project. Configure an external OAuth audience and add both addresses as test users.
Create a Desktop app OAuth client and download its JSON.</p>{imp}{connect}
<p>Connected accounts: {H(", ".join(addresses) or "None yet")}</p></section><p>Checks run every 30 minutes from 08:00 to 22:00 IST while the app is running.</p>''')

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def respond(self,body,code=200,kind="text/html; charset=utf-8"):
        data=body.encode()
        self.send_response(code)
        self.send_header("Content-Type",kind)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'self'; form-action 'self' https://accounts.google.com; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def redirect(self,url):
        self.send_response(303)
        self.send_header("Location",url)
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
    def check(self):
        if self.headers.get("Host")!=f"127.0.0.1:{PORT}":
            raise ValueError("Open the local MailDesk address")
    def error(self,exc):
        self.respond(page("Attention needed",f'<h1>Attention needed</h1><p>{H(exc)}</p><a href="/">Review queue</a> · <a href="/setup">Setup</a>'),400)
    def do_GET(self):
        try:
            self.check()
            u=urlsplit(self.path)
            q={k:v[0] for k,v in parse_qs(u.query).items()}
            if u.path=="/oauth" and not DEMO:
                state=auth.pop(q.get("state",""),None)
                if not state or time.time()>state[1]:
                    raise ValueError("Expired account connection")
                res=e.exchange(dict(code=q["code"],grant_type="authorization_code",redirect_uri=ORIGIN+"/oauth",code_verifier=state[0]))
                address=e.request(e.API+"profile",token=res["access_token"])["emailAddress"]
                secret=e.protect(res["refresh_token"].encode())
                with e.db() as c:
                    c.execute("INSERT INTO accounts(email,secret) VALUES(?,?) ON CONFLICT(email) DO UPDATE SET secret=excluded.secret",(address,secret))
                e.cache.pop(address,None)
                e.wake.set()
                return self.redirect("/setup")
            if u.path=="/style.css":
                return self.respond((e.ROOT/"style.css").read_text(encoding="utf-8-sig"),kind="text/css")
            if u.path=="/":
                return self.respond(queue())
            if u.path=="/review":
                return self.respond(review(int(q["k"]),q.get("all")=="1"))
            if u.path=="/setup":
                return self.respond(setup())
            self.respond("Page not found",404)
        except Exception as exc:
            self.error(exc)
    def do_POST(self):
        try:
            self.check()
            if self.headers.get("Origin")!=ORIGIN:
                raise ValueError("Local origin required")
            size=int(self.headers.get("Content-Length",0))
            if not 0<size<11*1024*1024:
                raise ValueError("Request exceeds the attachment limit")
            data=self.rfile.read(size)
            files=[]
            typ=self.headers.get("Content-Type","")
            if typ.startswith("multipart/form-data"):
                parts=BytesParser(policy=policy.default).parsebytes(("Content-Type: "+typ+"\r\n\r\n").encode()+data)
                f={}
                for part in parts.iter_parts():
                    field=part.get_param("name",header="content-disposition")
                    val=part.get_payload(decode=True)
                    if part.get_filename():
                        files.append((part.get_filename(),val))
                    elif field!="files":
                        f[field]=val.decode()
                if sum(len(v) for _,v in files)>10*1024*1024:
                    raise ValueError("Maximum attachment size is 10 MB combined")
            else:
                f={k:v[0] for k,v in parse_qs(data.decode(),keep_blank_values=True).items()}
            if not secrets.compare_digest(f.get("csrf",""),csrf):
                raise ValueError("Reload this page to continue")
            if self.path=="/edit":
                return self.redirect(edit(f,files))
            if DEMO:
                raise ValueError("Sample mode")
            if self.path=="/sync":
                e.wake.set()
                return self.redirect("/")
            if self.path=="/import":
                cfg=json.loads(files[0][1].decode("utf-8-sig"))
                for name in ("client_id","client_secret"):
                    if not cfg["installed"][name]:
                        raise ValueError("Desktop client JSON required")
                with e.db() as c:
                    if c.execute("SELECT 1 FROM accounts LIMIT 1").fetchone() and cfg["installed"]["client_id"]!=e.config()["client_id"]:
                        raise ValueError("Use the original OAuth client for connected accounts")
                (e.DATA/"client.json").write_text(json.dumps(cfg),encoding="utf8")
                return self.redirect("/setup")
            if self.path=="/connect":
                state=secrets.token_urlsafe(32)
                verifier=secrets.token_urlsafe(64)
                auth[state]=(verifier,time.time()+600)
                challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
                return self.redirect("https://accounts.google.com/o/oauth2/v2/auth?"+urlencode(dict(client_id=e.config()["client_id"],response_type="code",
                    redirect_uri=ORIGIN+"/oauth",scope=e.SCOPES,access_type="offline",prompt="select_account consent",state=state,code_challenge_method="S256",code_challenge=challenge)))
            raise ValueError("Unknown action")
        except Exception as exc:
            self.error(exc)

def samples():
    with e.db() as c:
        for n,subject,body,draft,reason in [(1,"Call about your Angular experience","Could we arrange a call next week about the senior frontend role?","Thanks for reaching out. Could you share a few time slots for next week?","Recruiter requesting a call"),(2,"Complete the onboarding form","Please complete your onboarding form by Friday.","","Form requires your attention")]:
            a=f"personal{n}@example.com"
            m={"From":"Alex <alex@example.org>","To":a,"Cc":"team@example.org","Reply-To":"","Subject":subject,"Date":"Sample message","Message-ID":"<sample@example.org>","References":"","body":body,"files":[],"history":"","usage":{}}
            c.execute("INSERT OR IGNORE INTO cards(account,id,thread,mail,body,state,reason) VALUES(?,?,?,?,?,?,?)",(a,str(n),str(n),json.dumps(m),draft,"ready" if draft else "action",reason))

if __name__=="__main__":
    e.demo=DEMO
    e.DATA=e.DATA/("sample" if DEMO else "live")
    try:
        server=ThreadingHTTPServer(("127.0.0.1",PORT),Handler)
    except OSError as exc:
        if getattr(exc,"winerror",0)!=10048:
            raise
        if "--background" not in sys.argv:
            webbrowser.open(ORIGIN)
        sys.exit()
    e.init()
    if DEMO:
        samples()
    else:
        threading.Thread(target=e.worker,daemon=True).start()
    if "--background" not in sys.argv:
        webbrowser.open(ORIGIN)
    server.serve_forever()

