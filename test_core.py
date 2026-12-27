import json
import tempfile
import unittest
from pathlib import Path
from core import *

# Synthetic fixtures; never load or ship real user data.
TASK_TYPES = ("example-writing", "example-review")

def example_task():
    t=fresh()
    t.update(project="Example project",category="Sample category")
    return t

def review(rid=1,score=5,dt="2024-01-21T02:30:00.000Z",updated=None):
    return {"id":rid,"ratingScore":score,"reviewedAt":dt,"updatedAt":updated or dt,"taskId":"task-a",
            "comment":"Not retained","reviewerId":"Not retained"}

def flight(records):
    return "<html><script>self.__next_f.push("+json.dumps([1,json.dumps({"reviews":records})])+");</script></html>"

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=Store(self.tmp.name)
        for typ in TASK_TYPES:self.s.set_config("Example project","Sample category",typ,None,None)
    def tearDown(self):
        self.s.close(); self.tmp.cleanup()
    def test_new_database_has_no_preloaded_data(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(d)
            self.assertEqual(store.configs(),[])
            self.assertEqual(store.tasks(),[])
            self.assertEqual(store.qa_summary()["n"],0)
            draft=store.load_draft()
            self.assertEqual((draft["project"],draft["category"],draft["task_type"]),("","",""))
            store.close()
    def test_existing_local_defaults_preserved(self):
        self.s.close()
        self.s=Store(self.tmp.name)
        self.assertEqual(len(self.s.configs()),2)
        self.assertEqual(self.s.config("Example project","Sample category",TASK_TYPES[0])["task_type"],TASK_TYPES[0])
    def test_timer(self):
        t=example_task(); start(t,100); self.assertEqual(elapsed(t,130),30)
        pause(t,now=140); self.assertEqual(elapsed(t,1000),40)
        start(t,2000); pause(t,True,2020); self.assertEqual(t["elapsed"],60)
        self.assertEqual(t["state"],"Stopped")
    def test_pay(self):
        t=example_task();t.update(elapsed=11700,cap=7200,rate=32)
        m=metrics(t);self.assertEqual(m["earnings"],64.0);self.assertEqual(m["excess"],4500)
        self.assertAlmostEqual(m["effective"],19.692307692,places=5)
        t["cap"]=None;self.assertIsNone(metrics(t)["earnings"])
    def test_snapshot(self):
        t=example_task();t.update(task_type=TASK_TYPES[0],cap=7200,rate=32,elapsed=10000)
        self.s.save_task(t); self.s.set_config(t["project"],t["category"],t["task_type"],5400,44)
        self.assertEqual(self.s.tasks()[0]["cap"],7200)
        self.s.save_task(t);self.assertEqual(len(self.s.tasks()),1)
        self.assertTrue((Path(self.tmp.name)/"tasks"/t["id"]/"task.json").exists())
    def test_draft(self):
        t=example_task();t["notes"]="preserve";self.s.save_draft(t);self.assertEqual(self.s.load_draft()["notes"],"preserve")
    def test_parse_and_dedup(self):
        raw=flight([review(),review(2,4,"2024-01-22T15:00:00Z")])
        rows=parse_reviews(raw)
        self.assertEqual(len(rows),2); self.assertNotIn("comment",rows[0]); self.assertNotIn("reviewerId",rows[0])
        if EASTERN:self.assertEqual(rows[0]["review_date"],"2024-01-20")
        self.assertEqual(self.s.import_reviews(rows),(2,0));self.assertEqual(self.s.import_reviews(rows),(0,0))
        self.assertEqual(self.s.qa_summary()["n"],2)
        update=parse_reviews(flight([review(1,3,updated="2024-01-23T12:00:00Z")]))
        self.assertEqual(self.s.import_reviews(update),(0,1));self.assertEqual(self.s.qa_summary()["n"],2)
        self.assertEqual(self.s.import_reviews(rows),(0,0))
        self.assertEqual(self.s.review_counts("2024-01-01","2024-01-31")[3],1)
    def test_delete_keeps_recovery_and_other_data(self):
        t=example_task();t.update(task_type=TASK_TYPES[0],notes="test",cap=7200,rate=32)
        self.s.save_task(t);self.s.save_draft(t)
        folder=Path(self.tmp.name)/"tasks"/t["id"]/"screenshots"
        folder.mkdir();(folder/"example.png").write_bytes(b"test attachment")
        t2=example_task();t2["task_type"]=TASK_TYPES[1];self.s.save_task(t2)
        self.s.import_reviews(parse_reviews(flight([review()])))
        self.assertEqual(self.s.delete_tasks([t["id"],t["id"]]),1)
        self.assertEqual([row["id"] for row in self.s.tasks()],[t2["id"]])
        self.assertNotEqual(self.s.load_draft()["id"],t["id"])
        self.assertEqual(self.s.qa_summary()["n"],1)
        self.assertEqual(len(self.s.configs()),len(TASK_TYPES))
        row=self.s.db.execute("SELECT * FROM deleted_tasks").fetchone()
        self.assertEqual(json.loads(row["data"])["notes"],"test")
        self.assertTrue((Path(self.tmp.name)/row["folder"]/"screenshots"/"example.png").exists())
        self.assertFalse(folder.exists())
    def test_clear_history(self):
        ts=[example_task(),example_task()]
        for t in ts:
            t["task_type"]=TASK_TYPES[0];self.s.save_task(t)
        d=fresh(); self.s.save_draft(d)
        self.assertEqual(self.s.delete_tasks([t["id"] for t in ts]),2)
        self.assertEqual(self.s.tasks(),[])
        self.assertEqual(self.s.load_draft()["id"],d["id"])
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM deleted_tasks").fetchone()[0],2)
    def test_daily_chart(self):
        rows=parse_reviews(flight([review(1,5,"2024-01-21T15:00:00Z"),review(2,3,"2024-01-21T16:00:00Z"),review(3,4,"2024-01-22T15:00:00Z")]))
        self.s.import_reviews(rows)
        daily=self.s.review_daily("2024-01-21","2024-01-22","task-a")
        self.assertEqual(daily,[{"review_date":"2024-01-21","n":2,"avg":4.0},{"review_date":"2024-01-22","n":1,"avg":4.0}])
        self.assertEqual(self.s.review_daily("2024-01-21","2024-01-22","missing"),[])
    def test_delete_default_preserves_history(self):
        t=example_task();t.update(task_type=TASK_TYPES[0],cap=7200,rate=32,elapsed=10000)
        p,c,tid=t["project"],t["category"],t["task_type"]
        self.s.set_config(p,c,tid,7200,32)
        self.s.save_task(t);self.s.save_draft(t)
        self.s.import_reviews(parse_reviews(flight([review()])))
        self.assertTrue(self.s.delete_config(p,c,tid))
        self.assertFalse(self.s.delete_config(p,c,tid))
        self.assertEqual(self.s.config(p,c,tid),{})
        self.assertEqual(self.s.tasks()[0]["cap"],7200)
        self.assertEqual(self.s.load_draft()["rate"],32)
        self.assertEqual(self.s.qa_summary()["n"],1)
        self.s.close();self.s=Store(self.tmp.name)
        self.assertEqual(self.s.config(p,c,tid),{})
        self.s.set_config(p,c,tid,5400,44)
        self.assertEqual(self.s.config(p,c,tid)["cap"],5400)
        self.assertEqual(self.s.tasks()[0]["cap"],7200)
    def test_clock(self):
        self.assertEqual(parse_clock("2:00"),7200);self.assertEqual(parse_clock("2:00:00"),7200)
        self.assertIsNone(parse_clock(""))
        with self.assertRaises(ValueError):parse_clock("2:99")
    def test_bad_source(self):
        with self.assertRaises(ValueError):parse_reviews("<html>no data</html>")
    def test_invalid_dates(self):
        with self.assertRaises(ValueError):self.s.review_counts("2024-01-31","2024-01-01")
    def test_export(self):
        t=example_task();t.update(task_type=TASK_TYPES[0],cap=7200,rate=32,elapsed=7200)
        out=Path(self.tmp.name)/"a.csv";export_csv(out,[t]);self.assertIn("64.0",out.read_text())
if __name__=="__main__":unittest.main()
