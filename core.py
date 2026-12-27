"""Local data model and pure reporting helpers. No network or browser access."""
import csv
import json
import re
import sqlite3
import time
import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

RATINGS = {5:"Exceptional",4:"Good",3:"Acceptable",2:"Below Expectations",1:"Unacceptable"}
try:
    EASTERN = ZoneInfo("America/New_York")
except ZoneInfoNotFoundError:
    EASTERN = None

def local(dt=None):
    # If IANA tz database isn't available, use the operating system's local zone.
    dt = dt or datetime.now(timezone.utc)
    return dt.astimezone(EASTERN) if EASTERN else dt.astimezone()

def today():
    return local().date().isoformat()

def week_range():
    d = local().date()
    a = d-timedelta(days=d.weekday())
    return a.isoformat(), (a+timedelta(days=6)).isoformat()

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def clock(seconds):
    if seconds is None: return "—"
    n = max(0,int(seconds))
    return f"{n//3600:02d}:{n%3600//60:02d}:{n%60:02d}"

def parse_clock(value):
    value = value.strip()
    if not value: return None
    if not re.fullmatch(r"\d+:[0-5]\d(?::[0-5]\d)?",value):
        raise ValueError("Use H:MM or H:MM:SS (for example 2:30:00).")
    p = [int(x) for x in value.split(":")]
    return p[0]*3600+p[1]*60+(p[2] if len(p)==3 else 0)

def fresh():
    return dict(id=str(uuid.uuid4()), project="", category="",
                task_type="", submission_id="", date=today(), notes="", flagged=False,
                flag_reason="", flag_notes="", flag_status="Open", attachments=[],
                elapsed=0.0, running_since=None, started_at=None, ended_at=None,
                cap=None, rate=None, settings_locked=False, state="Ready")

def elapsed(task, now=None):
    return max(0,float(task["elapsed"])+(max(0,(time.time() if now is None else now)-task["running_since"]) if task["running_since"] is not None else 0))

def start(task, now=None):
    if task["running_since"] is None:
        task["running_since"]=time.time() if now is None else now
        task["started_at"]=task["started_at"] or now_iso()
        task["ended_at"]=None
        task["settings_locked"]=True
        task["state"]="Running"

def pause(task, stop=False, now=None):
    task["elapsed"]=elapsed(task,now)
    task["running_since"]=None
    task["state"]="Stopped" if stop else "Paused"
    if stop: task["ended_at"]=now_iso()

def metrics(task):
    sec=elapsed(task)
    cap=task.get("cap")
    billable=min(sec,cap) if cap is not None else None
    earnings=billable*task["rate"]/3600 if billable is not None and task.get("rate") is not None else None
    return dict(actual=sec,billable=billable,excess=sec-billable if billable is not None else None,
                earnings=earnings,effective=earnings*3600/sec if earnings is not None and sec else None)

class FlightParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts=[]; self.in_script=False
    def handle_starttag(self, tag, attrs):
        if tag=="script": self.in_script=True
    def handle_endtag(self,tag):
        if tag=="script": self.in_script=False
    def handle_data(self,data):
        if not self.in_script: return
        for match in re.finditer(r"self\.__next_f\.push\(",data):
            try:
                a,_=json.JSONDecoder().raw_decode(data[match.end():])
                if isinstance(a,list) and len(a)>1 and isinstance(a[1],str): self.parts.append(a[1])
            except (ValueError,TypeError): pass

def parse_reviews(raw):
    """Decode inert serialized JSON only. Retain minimal review fields."""
    parser=FlightParser()
    parser.feed(raw)
    candidates=["".join(parser.parts),raw] if parser.parts else [raw,raw.replace(r'\"','"')]
    rows={}
    for content in candidates:
        # Scan JSON objects with an id key; never execute embedded scripts.
        for m in re.finditer(r'\{\s*"id"\s*:',content):
            try: obj,_=json.JSONDecoder().raw_decode(content[m.start():])
            except ValueError: continue
            if not isinstance(obj,dict) or not {"id","reviewedAt","ratingScore","taskId"} <= obj.keys(): continue
            try:
                rid=str(obj["id"])
                score=int(obj["ratingScore"])
                dt=datetime.fromisoformat(obj["reviewedAt"].replace("Z","+00:00"))
                if dt.tzinfo is None or score not in RATINGS or not rid: continue
            except (TypeError,ValueError,AttributeError): continue
            rows[rid]=dict(id=rid, reviewed_at=dt.astimezone(timezone.utc).isoformat(),
                           review_date=local(dt).date().isoformat(), score=score,
                           task_type=str(obj["taskId"]), updated_at=obj.get("updatedAt") or obj["reviewedAt"])
        if rows: break
    if not rows: raise ValueError("No individual QA review records found. Paste the full QA Feedback page source.")
    return list(rows.values())

class Store:
    def __init__(self, root):
        self.root=Path(root).expanduser().resolve()
        self.root.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.root/"tracker.sqlite3")
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS settings(project TEXT,category TEXT,task_type TEXT,cap INTEGER,rate REAL,
          PRIMARY KEY(project,category,task_type));
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS draft(id INTEGER PRIMARY KEY CHECK(id=1),data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS deleted_tasks(archive_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, deleted_at TEXT NOT NULL, data TEXT NOT NULL, folder TEXT);
        CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, reviewed_at TEXT, review_date TEXT,
          score INTEGER, task_type TEXT, updated_at TEXT);
        CREATE TABLE IF NOT EXISTS imports(imported_at TEXT, parsed INTEGER, added INTEGER, updated INTEGER);
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
        """)
        # New databases start empty; existing locally configured defaults are preserved.
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO meta VALUES('seeded','1')")
    def configs(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM settings ORDER BY project, category, task_type")]
    def config(self, project,category,task_type):
        r=self.db.execute("SELECT * FROM settings WHERE project=? AND category=? AND task_type=?",(project,category,task_type)).fetchone()
        return dict(r) if r else {}
    def set_config(self,p,c,t,cap,rate):
        if not all(x.strip() for x in [p,c,t]): raise ValueError("Project, category and task type are required.")
        with self.db: self.db.execute("INSERT OR REPLACE INTO settings VALUES(?,?,?,?,?)",(p,c,t,cap,rate))
    def delete_config(self, project, category, task_type):
        """Remove a default, not any saved task or QA review."""
        with self.db:
            result=self.db.execute("DELETE FROM settings WHERE project=? AND category=? AND task_type=?",
                                   (project,category,task_type))
            return result.rowcount==1
    def load_draft(self):
        r=self.db.execute("SELECT data FROM draft WHERE id=1").fetchone()
        return json.loads(r[0]) if r else fresh()
    def save_draft(self,task):
        with self.db: self.db.execute("INSERT OR REPLACE INTO draft VALUES(1,?)",(json.dumps(task),))
    def save_task(self,task):
        if not all(str(task[k]).strip() for k in ("project","category","task_type")):
            raise ValueError("Select a project, category and task type.")
        date.fromisoformat(task["date"])
        copy=dict(task)
        # Saved file is a snapshot, not a running stopwatch.
        copy["elapsed"]=elapsed(task); copy["running_since"]=None
        copy["saved_at"]=now_iso()
        if copy["state"]=="Running": copy["state"]="Paused"
        with self.db: self.db.execute("INSERT OR REPLACE INTO tasks VALUES(?,?)",(copy["id"],json.dumps(copy)))
        self.export_task(copy)
        return copy
    def tasks(self):
        rows=[json.loads(r[0]) for r in self.db.execute("SELECT data FROM tasks")]
        return sorted(rows,key=lambda t:(t["date"],t.get("saved_at","")),reverse=True)
    def delete_tasks(self, ids):
        """Remove selected saved tasks from reports; keep recoverable local copies."""
        ids=list(dict.fromkeys(ids))
        if not ids: return 0
        for task_id in ids:
            if str(uuid.UUID(task_id)) != task_id:
                raise ValueError("Invalid task identifier.")
        moves=[]
        n=0
        try:
            with self.db:
                for task_id in ids:
                    row=self.db.execute("SELECT data FROM tasks WHERE id=?",(task_id,)).fetchone()
                    if row is None: continue
                    aid=str(uuid.uuid4())
                    source=self.root/"tasks"/task_id
                    dest=self.root/"deleted_tasks"/aid
                    if source.exists():
                        dest.parent.mkdir(parents=True,exist_ok=True)
                        source.rename(dest)
                        moves.append((source,dest))
                        folder=str(dest.relative_to(self.root))
                    else: folder=None
                    self.db.execute("INSERT INTO deleted_tasks VALUES(?,?,?,?,?)",(aid,task_id,now_iso(),row["data"],folder))
                    self.db.execute("DELETE FROM tasks WHERE id=?",(task_id,))
                    n+=1
                draft=self.load_draft()
                if draft["id"] in ids:
                    self.save_draft_inside_transaction(fresh())
        except Exception:
            for source,dest in reversed(moves):
                if dest.exists(): dest.rename(source)
            raise
        return n
    def save_draft_inside_transaction(self,task):
        self.db.execute("INSERT OR REPLACE INTO draft VALUES(1,?)",(json.dumps(task),))
    def export_task(self,task):
        folder=self.root/"tasks"/task["id"]; folder.mkdir(parents=True,exist_ok=True)
        target=folder/"task.json"; tmp=target.with_suffix(".tmp")
        tmp.write_text(json.dumps(task,indent=2,ensure_ascii=False),encoding="utf-8")
        tmp.replace(target)
    def import_reviews(self,rows):
        added=updated=0
        with self.db:
            for r in rows:
                old=self.db.execute("SELECT * FROM reviews WHERE id=?",(r["id"],)).fetchone()
                if old:
                    if dict(old)==r: continue
                    if str(old["updated_at"])>str(r["updated_at"]): continue
                    updated+=1
                else: added+=1
                self.db.execute("INSERT OR REPLACE INTO reviews VALUES(:id,:reviewed_at,:review_date,:score,:task_type,:updated_at)",r)
            self.db.execute("INSERT INTO imports VALUES(?,?,?,?)",(now_iso(),len(rows),added,updated))
        return added,updated
    def review_counts(self,a,b,task_type=""):
        date.fromisoformat(a); date.fromisoformat(b)
        if a>b: raise ValueError("Start date must be on or before end date.")
        query="SELECT score,COUNT(*) n FROM reviews WHERE review_date BETWEEN ? AND ?"
        params=[a,b]
        if task_type: query+=" AND task_type=?"; params.append(task_type)
        return Counter({r["score"]:r["n"] for r in self.db.execute(query+" GROUP BY score",params)})
    def review_daily(self,a,b,task_type=""):
        date.fromisoformat(a); date.fromisoformat(b)
        if a>b: raise ValueError("Start date must be on or before end date.")
        sql="SELECT review_date, COUNT(*) n, AVG(score) avg FROM reviews WHERE review_date BETWEEN ? AND ?"
        params=[a,b]
        if task_type: sql+=" AND task_type=?"; params.append(task_type)
        return [dict(row) for row in self.db.execute(sql+" GROUP BY review_date ORDER BY review_date",params)]
    def qa_summary(self):
        return self.db.execute("SELECT COUNT(*) n, AVG(score) avg, MIN(review_date) first, MAX(review_date) last FROM reviews").fetchone()
    def qa_types(self):
        return [r[0] for r in self.db.execute("SELECT DISTINCT task_type FROM reviews ORDER BY task_type")]
    def close(self): self.db.close()

def export_csv(path, tasks):
    cols=["date","project","category","task_type","submission_id","state","actual_seconds","cap_seconds","billable_seconds","excess_seconds","hourly_rate","estimated_earnings","flagged","notes","flag_notes"]
    with open(path,"w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols); w.writeheader()
        for t in tasks:
            m=metrics(t)
            w.writerow({**{k:t.get(k,"") for k in cols if k in t},"actual_seconds":round(m["actual"]),"cap_seconds":t["cap"],"billable_seconds":m["billable"],"excess_seconds":m["excess"],"hourly_rate":t["rate"],"estimated_earnings":round(m["earnings"],2) if m["earnings"] is not None else ""})
