"""Task Tracker — a standalone, local Tkinter application."""
import argparse
import math
import shutil
import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from pathlib import Path
from datetime import date
import uuid

from core import (Store, RATINGS, fresh, today, week_range, elapsed, clock, start, pause,
                  metrics, parse_clock, parse_reviews, export_csv, EASTERN)

def money(n):
    return "—" if n is None else f"${n:,.2f}"

def number(s):
    if not s.strip(): return None
    n=float(s)
    if not math.isfinite(n) or n<0: raise ValueError("Enter a nonnegative finite number.")
    return n

def text_value(widget): return widget.get("1.0","end-1c")

class App:
    def __init__(self, root, store):
        self.root=root; self.store=store; self.task=store.load_draft(); self.loading=False
        self.last_draft=None
        root.title("Task Tracker 0.4"); root.geometry("1020x790"); root.minsize(820,650)
        style=ttk.Style(root)
        style.configure("Title.TLabel",font=("TkDefaultFont",18,"bold"))
        style.configure("Timer.TLabel",font=("TkDefaultFont",36,"bold"))
        style.configure("Metric.TLabel",font=("TkDefaultFont",12,"bold"))
        style.configure("TButton",padding=5)
        style.configure("Treeview",rowheight=26)
        self.nb=ttk.Notebook(root); self.nb.pack(fill="both",expand=True,padx=12,pady=(12,4))
        self.tabs={}
        for name in ["Tracker","Task history","QA import","QA charts","Analytics & bonus","Settings"]:
            f=ttk.Frame(self.nb,padding=12); self.nb.add(f,text=name); self.tabs[name]=f
        self.status=tk.StringVar(value="Ready • Local data only")
        ttk.Label(root,textvariable=self.status,anchor="w").pack(fill="x",padx=16,pady=(0,8))
        self.build_tracker(); self.build_history(); self.build_import(); self.build_analytics(); self.build_charts(); self.build_settings()
        self.load_task(self.task); self.refresh_history(); self.refresh_qa(); self.refresh_settings()
        self.nb.bind("<<NotebookTabChanged>>",lambda e:self.on_tab())
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.after(250,self.tick)

    def report(self,msg): self.status.set(msg)
    def error(self,e): messagebox.showerror("Task Tracker",str(e),parent=self.root)
    def field(self,parent,row,name,var,values=None,width=24):
        ttk.Label(parent,text=name).grid(row=row,column=0,sticky="w",pady=3,padx=(0,8))
        w=ttk.Entry(parent,textvariable=var,width=width) if values is None else ttk.Combobox(parent,textvariable=var,values=values,width=width)
        w.grid(row=row,column=1,sticky="ew",pady=3)
        return w
    def button(self,parent,label,fn,**kw):
        b=ttk.Button(parent,text=label,command=fn,**kw); b.pack(side="left",padx=(0,5)); return b

    def build_tracker(self):
        f = self.tabs["Tracker"]
        f.columnconfigure(0, weight=1, uniform="tracker", minsize=365)
        f.columnconfigure(1, weight=1, uniform="tracker", minsize=365)
        f.rowconfigure(2, weight=1)
        ttk.Label(f,text="Current task",style="Title.TLabel").grid(row=0,column=0,sticky="w",pady=(0,8))
        self.dirty=tk.StringVar(value="Draft saved locally")
        ttk.Label(f,textvariable=self.dirty).grid(row=0,column=1,sticky="e")
        meta=ttk.LabelFrame(f,text="Task information",padding=10); meta.grid(row=1,column=0,sticky="nsew",padx=(0,6)); meta.columnconfigure(1,weight=1)
        self.v={k:tk.StringVar() for k in ["project","category","task_type","submission_id","date","cap","rate","flag_reason","flag_status"]}
        self.project=self.field(meta,0,"Project",self.v["project"],[])
        self.category=self.field(meta,1,"Category",self.v["category"],[])
        self.type=self.field(meta,2,"Task type ID",self.v["task_type"],[],width=30)
        self.field(meta,3,"Submission ID",self.v["submission_id"])
        self.field(meta,4,"Task date (YYYY-MM-DD)",self.v["date"])
        self.field(meta,5,"Billable time cap (H:MM:SS)",self.v["cap"])
        self.field(meta,6,"Hourly rate ($)",self.v["rate"])
        for w in [self.project,self.category,self.type]:
            w.bind("<<ComboboxSelected>>",self.select_type)
            w.bind("<Return>",self.select_type)
        ttk.Button(meta,text="Load current type defaults",command=self.load_defaults).grid(row=7,column=1,sticky="e",pady=3)
        timer=ttk.LabelFrame(f,text="Time & earnings",padding=10); timer.grid(row=1,column=1,sticky="nsew",padx=(6,0))
        self.timer=tk.StringVar(); self.timer_state=tk.StringVar(); self.metric=tk.StringVar()
        ttk.Label(timer,textvariable=self.timer,style="Timer.TLabel",anchor="center").pack(fill="x")
        ttk.Label(timer,textvariable=self.timer_state,anchor="center").pack(fill="x",pady=(0,6))
        controls = ttk.Frame(timer)
        controls.pack(fill="x", pady=2)

        controls.columnconfigure(0, weight=2, uniform="buttons")
        controls.columnconfigure(1, weight=1, uniform="buttons")
        controls.columnconfigure(2, weight=1, uniform="buttons")

        ttk.Button(controls, text="Start / Resume", command=self.start_timer, width=0).grid(
            row=0, column=0, sticky="ew", padx=2
        )

        ttk.Button(controls, text="Pause", command=lambda:self.pause_timer(False), width=0).grid(
            row=0, column=1, sticky="ew", padx=2
        )

        ttk.Button(controls, text="Stop", command=lambda:self.pause_timer(True), width=0).grid(
            row=0, column=2, sticky="ew", padx=2
        )
        ttk.Button(timer,text="Correct elapsed time",command=self.correct_time).pack(pady=3)
        ttk.Label(timer,textvariable=self.metric,justify="left",style="Metric.TLabel").pack(anchor="w",pady=(5,0))
        note=ttk.LabelFrame(f,text="Task notes",padding=8); note.grid(row=2,column=0,sticky="nsew",padx=(0,6),pady=8)
        self.notes=tk.Text(note,wrap="word",height=9,width=1,undo=True); self.notes.pack(fill="both",expand=True)
        flags=ttk.LabelFrame(f,text="Discrepancy / incident",padding=8); flags.grid(row=2,column=1,sticky="nsew",padx=(6,0),pady=8)
        self.flagged=tk.BooleanVar()
        ttk.Checkbutton(flags,text="Flag this task",variable=self.flagged,command=self.toggle_flag).pack(anchor="w")
        self.flag_panel=ttk.Frame(flags); self.flag_panel.columnconfigure(1,weight=1)
        self.field(self.flag_panel,0,"Reason",self.v["flag_reason"],["Technical issue","Time discrepancy","Payment discrepancy","QA disagreement","Instructions issue","Submission issue","Other"])
        self.field(self.flag_panel,1,"Status",self.v["flag_status"],["Open","Resolved"])
        self.flag_notes=tk.Text(self.flag_panel,height=4,width=1, wrap="word",undo=True); self.flag_notes.grid(row=2,column=0,columnspan=2,sticky="nsew",pady=4)
        self.attlist=tk.Listbox(self.flag_panel,height=3,exportselection=False); self.attlist.grid(row=3,column=0,columnspan=2,sticky="ew")
        actions=ttk.Frame(self.flag_panel); actions.grid(row=4,column=0,columnspan=2,sticky="w",pady=5)
        self.button(actions,"Add screenshots",self.add_attach); self.button(actions,"Open",self.open_attachment); self.button(actions,"Remove",self.remove_attach)
        self.flag_panel.rowconfigure(2,weight=1)
        bottom=ttk.Frame(f); bottom.grid(row=3,column=0,columnspan=2,sticky="ew")
        self.button(bottom, "Save task", self.save)
        self.button(bottom, "Save & Next", self.save_next)
        self.button(bottom, "New task / Reset", self.reset)
        ttk.Label(bottom,text="Saving keeps the task and timer on screen.").pack(side="right")

    def sync(self,strict=False):
        if self.loading:return
        for k in ["project","category","task_type","submission_id","date","flag_reason","flag_status"]:
            self.task[k]=self.v[k].get().strip()
        self.task.update(notes=text_value(self.notes),flagged=bool(self.flagged.get()),flag_notes=text_value(self.flag_notes))
        if strict:
            date.fromisoformat(self.task["date"])
            self.task["cap"]=parse_clock(self.v["cap"].get())
            self.task["rate"]=number(self.v["rate"].get())
        else:
            try: self.task["cap"]=parse_clock(self.v["cap"].get()); self.task["rate"]=number(self.v["rate"].get())
            except ValueError: pass

    def refresh_type_lists(self):
        configs=self.store.configs()
        p=self.v["project"].get(); c=self.v["category"].get()
        self.project["values"]=sorted({r["project"] for r in configs})
        self.category["values"]=sorted({r["category"] for r in configs if r["project"]==p})
        self.type["values"]=[r["task_type"] for r in configs if r["project"]==p and r["category"]==c]
    def select_type(self,event=None):
        self.refresh_type_lists()
        if not self.task["settings_locked"]: self.load_defaults(confirm=False)
    def load_defaults(self,confirm=True):
        if self.task["settings_locked"] and confirm and not messagebox.askyesno("Replace task settings?","Replace this task’s captured cap and rate with the current defaults?",parent=self.root):return
        r=self.store.config(self.v["project"].get(),self.v["category"].get(),self.v["task_type"].get())
        self.v["cap"].set(clock(r.get("cap")) if r.get("cap") is not None else "")
        self.v["rate"].set(str(r["rate"]) if r.get("rate") is not None else "")

    def load_task(self,t):
        self.loading=True; self.task=t
        for k in self.v:
            val=t.get(k,"")
            if k=="cap": val=clock(val) if val is not None else ""
            if k=="rate": val="" if val is None else str(val)
            self.v[k].set(val)
        self.notes.delete("1.0","end"); self.notes.insert("1.0",t["notes"]); self.notes.edit_reset()
        self.flag_notes.delete("1.0","end"); self.flag_notes.insert("1.0",t["flag_notes"]); self.flag_notes.edit_reset()
        self.flagged.set(t["flagged"]); self.refresh_type_lists(); self.show_flag(); self.refresh_attach()
        self.loading=False; self.last_draft=None
    def show_flag(self):
        if self.flagged.get(): self.flag_panel.pack(fill="both",expand=True,pady=4)
        else: self.flag_panel.pack_forget()
    def toggle_flag(self):
        if not self.flagged.get() and (text_value(self.flag_notes).strip() or self.task["attachments"] or self.v["flag_reason"].get()):
            if not messagebox.askyesno("Remove flag?","Hide the flag? Its notes and attachments are retained unless removed separately.",parent=self.root):
                self.flagged.set(True)
        self.show_flag()
    def refresh_attach(self):
        self.attlist.delete(0,"end")
        for a in self.task["attachments"]: self.attlist.insert("end",a["name"])
    def add_attach(self):
        paths=filedialog.askopenfilenames(parent=self.root,title="Select screenshots",filetypes=[("Images","*.png *.jpg *.jpeg *.webp *.gif *.bmp"),("All files","*")])
        try:
            folder=self.store.root/"tasks"/self.task["id"]/"screenshots"; folder.mkdir(parents=True,exist_ok=True)
            for p in paths:
                src=Path(p)
                if src.suffix.lower() not in {".png",".jpg",".jpeg",".webp",".gif",".bmp"}: raise ValueError("Choose an image file.")
                dst=folder/(uuid.uuid4().hex[:10]+"_"+src.name); shutil.copy2(src,dst)
                self.task["attachments"].append({"name":src.name,"path":str(dst.relative_to(self.store.root))})
            self.refresh_attach(); self.sync(); self.store.save_draft(self.task)
        except Exception as e:self.error(e)
    def open_local(self,path):
        """Open a user-selected local file/folder using the operating system."""
        path=Path(path).resolve()
        if not path.is_relative_to(self.store.root) or not path.exists():
            raise ValueError("This local file or folder is unavailable.")
        if sys.platform=="darwin": subprocess.Popen(["open",str(path)])
        elif os.name=="nt": os.startfile(str(path))
        else: subprocess.Popen(["xdg-open",str(path)])
    def open_attachment(self):
        selected=self.attlist.curselection()
        if not selected: return
        try:self.open_local(self.store.root/self.task["attachments"][selected[0]]["path"])
        except Exception as e:self.error(e)
    def remove_attach(self):
        selected=self.attlist.curselection()
        if selected and messagebox.askyesno("Remove attachment?","Remove this attachment from the current record? Original files are not deleted.",parent=self.root):
            self.task["attachments"].pop(selected[0]); self.refresh_attach(); self.sync(); self.store.save_draft(self.task)

    def start_timer(self):
        try:
            self.sync(True)
            if not self.task["task_type"]: raise ValueError("Select or enter a task type first.")
            start(self.task); self.store.save_draft(self.task)
        except Exception as e:self.error(e)
    def pause_timer(self,stop):
        self.sync(); pause(self.task,stop); self.store.save_draft(self.task)
    def correct_time(self):
        if self.task["running_since"] is not None:
            return messagebox.showinfo("Pause timer","Pause the timer before correcting elapsed time.",parent=self.root)
        s=simpledialog.askstring("Correct elapsed time","Enter actual elapsed time (H:MM:SS):",initialvalue=clock(elapsed(self.task)),parent=self.root)
        if s is not None:
            try:
                n=parse_clock(s)
                if n is None: raise ValueError("Enter a duration.")
                self.task["elapsed"]=n; self.task["settings_locked"]=True; self.task["state"]="Paused"; self.store.save_draft(self.task)
            except Exception as e:self.error(e)
    def tick(self):
        try:
            self.sync(); m=metrics(self.task); self.timer.set(clock(m["actual"]))
            cap=self.task.get("cap")
            self.timer_state.set(self.task["state"]+(" • Cap reached" if cap is not None and m["actual"]>=cap else ""))
            self.metric.set(f"Billable: {clock(m['billable'])}    Over cap: {clock(m['excess'])}\nEstimated: {money(m['earnings'])}    Effective/hr: {money(m['effective'])}"+("\nSet cap and rate to calculate pay." if cap is None or self.task["rate"] is None else ""))
            import json
            key=json.dumps(self.task,sort_keys=True)
            if key!=self.last_draft:
                self.store.save_draft(self.task); self.last_draft=key; self.dirty.set("Draft autosaved locally")
        except Exception as e:self.report("Autosave error: "+str(e))
        self.root.after(500,self.tick)
    def save(self):
        try:
            self.sync(True); self.store.save_task(self.task); self.store.save_draft(self.task)
            self.refresh_history(); self.report("Task saved to SQLite and JSON; current task retained.")
            return True
        except Exception as e:self.error(e); return False
    def save_next(self):
        if self.task["state"] == "Ready" and elapsed(self.task) == 0:
            self.report("No task to save.")
            return

        if not self.save():
            return

        new = fresh()

        for key in ["project", "category", "task_type", "cap", "rate"]:
            new[key] = self.task[key]

        self.load_task(new)
        self.store.save_draft(self.task)
        self.report("Task saved. Next task ready.")
    def reset(self):
        choice=messagebox.askyesnocancel("New task / Reset","Clear the current timer, fields and notes?\n\nYes = Save & reset\nNo = Reset without saving\nCancel = Keep working",parent=self.root)
        if choice is None:return
        if choice and not self.save():return
        new=fresh()
        configs=self.store.configs()
        current_project=self.v["project"].get()
        current_category=self.v["category"].get()
        if any(r["project"]==current_project and r["category"]==current_category for r in configs):
            new.update(project=current_project,category=current_category)
        self.load_task(new); self.store.save_draft(self.task); self.report("New task ready.")
    def close(self):
        try:
            self.sync(); self.store.save_draft(self.task); self.store.close(); self.root.destroy()
        except Exception as e:self.error(e)

    def build_history(self):
        f=self.tabs["Task history"]
        ttk.Label(f,text="Saved tasks",style="Title.TLabel").pack(anchor="w")
        bar=ttk.Frame(f); bar.pack(fill="x",pady=8)
        self.search=tk.StringVar(); self.only_flags=tk.BooleanVar()
        ttk.Entry(bar,textvariable=self.search,width=35).pack(side="left",padx=(0,6))
        self.search.trace_add("write",lambda *_:self.refresh_history())
        ttk.Checkbutton(bar,text="Flagged only",variable=self.only_flags,command=self.refresh_history).pack(side="left")
        cols=("date","type","actual","bill","earn","flag")
        self.tree=ttk.Treeview(f,columns=cols,show="headings",selectmode="extended")
        for c,title,w in zip(cols,["Date","Task type","Actual","Billable","Estimated","Flag"],[100,350,85,85,90,65]):
            self.tree.heading(c,text=title); self.tree.column(c,width=w,anchor="w")
        self.tree.pack(fill="both",expand=True); self.tree.bind("<Double-1>",lambda e:self.open_history())
        actions=ttk.Frame(f); actions.pack(fill="x",pady=8)
        self.button(actions,"Open / edit selected",self.open_history); self.button(actions,"Open Task Folder",self.open_task_folder); self.button(actions,"Export CSV",self.export_history); self.button(actions,"Export task JSON",self.export_selected)
        delete_row=ttk.Frame(f); delete_row.pack(fill="x",pady=(0,8))
        self.button(delete_row,"Delete selected task(s)",self.delete_selected)
        self.button(delete_row,"Clear all task history",self.clear_history)
        self.hist_summary=tk.StringVar(); ttk.Label(f,textvariable=self.hist_summary).pack(anchor="w")
    def refresh_history(self):
        if not hasattr(self,"tree"):return
        self.tree.delete(*self.tree.get_children())
        q=self.search.get().lower(); self.visible=[]
        for t in self.store.tasks():
            if self.only_flags.get() and not t["flagged"]:continue
            if q and q not in " ".join(str(t[k]) for k in ["date","project","category","task_type","submission_id","notes"]).lower():continue
            self.visible.append(t); m=metrics(t)
            self.tree.insert("","end",iid=t["id"],values=(t["date"],t["task_type"],clock(m["actual"]),clock(m["billable"]),money(m["earnings"]),t["flag_status"] if t["flagged"] else ""))
        self.hist_summary.set(f"{len(self.visible)} saved tasks • double-click to edit • Shift/Command-click to select multiple")
    def selected_task(self):
        sel=self.tree.selection()
        if len(sel)!=1:
            if sel: messagebox.showinfo("Select one task","Choose just one task for this action.",parent=self.root)
            return None
        return next((t for t in self.visible if t["id"]==sel[0]),None)
    def open_task_folder(self):
        t=self.selected_task()
        if not t:return
        try:self.open_local(self.store.root/"tasks"/t["id"])
        except Exception as e:self.error(e)
    def delete_selected(self):
        self.delete_records(list(self.tree.selection()),False)
    def clear_history(self):
        self.delete_records([t["id"] for t in self.store.tasks()],True)
    def delete_records(self,ids,clear_all):
        if not ids:
            return messagebox.showinfo("No tasks","No saved tasks to delete.",parent=self.root)
        current=self.task["id"] in ids
        if current and self.task["running_since"] is not None:
            return messagebox.showinfo("Timer running","Stop or pause the current timer before deleting this task.",parent=self.root)
        self.sync()
        warning=(f"Remove {'ALL '+str(len(ids)) if clear_all else str(len(ids))+' selected'} saved task(s) from history and analytics?\n"
                 "QA reviews and task type settings will not change.\n"
                 "A local recovery copy is kept in deleted_tasks. Original screenshots are untouched.")
        if current:warning+="\nThe current draft belongs to one of these tasks and will also be reset."
        if not messagebox.askyesno("Confirm task deletion",warning,parent=self.root):return
        try:
            self.store.save_draft(self.task)
            count=self.store.delete_tasks(ids)
            if current:self.load_task(self.store.load_draft())
            self.refresh_history(); self.report(f"Removed {count} task(s) from history. Recovery copies retained.")
        except Exception as e:self.error(e)
    def open_history(self):
        t=self.selected_task()
        if not t:return
        if self.task["running_since"] is not None:return messagebox.showinfo("Timer running","Stop or pause the current timer before opening history.",parent=self.root)
        choice=messagebox.askyesnocancel("Open saved task?","This replaces the current draft.\nYes = Save current task first\nNo = Open without saving current draft\nCancel = Keep current draft",parent=self.root)
        if choice is None:return
        if choice and not self.save():return
        if choice: t=next((r for r in self.store.tasks() if r["id"]==t["id"]),t)
        self.load_task(t); self.store.save_draft(t); self.nb.select(self.tabs["Tracker"])
    def export_history(self):
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".csv",initialfile="tasks.csv")
        if path:
            try:export_csv(path,self.visible); self.report("CSV exported.")
            except Exception as e:self.error(e)
    def export_selected(self):
        t=self.selected_task()
        if not t:return
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",initialfile=t["id"]+".json")
        if path:
            try:
                import json
                Path(path).write_text(json.dumps(t,indent=2),encoding="utf-8"); self.report("JSON exported.")
            except Exception as e:self.error(e)

    def build_import(self):
        f=self.tabs["QA import"]
        ttk.Label(f,text="Import QA review records",style="Title.TLabel").pack(anchor="w")
        ttk.Label(f,text="Paste QA Feedback page source or choose a saved HTML/text file. Only review ID, date, score, task type and update timestamp are stored.",wraplength=830).pack(anchor="w",pady=8)
        self.qa_summary=tk.StringVar(); ttk.Label(f,textvariable=self.qa_summary,style="Metric.TLabel").pack(anchor="w",pady=4)
        self.source=tk.Text(f,wrap="none",height=12,undo=False); self.source.pack(fill="both",expand=True,pady=8)
        row=ttk.Frame(f); row.pack(fill="x")
        self.button(row,"Import pasted source",self.import_paste); self.button(row,"Import HTML / text file",self.import_file); self.button(row,"Clear pasted text",lambda:self.source.delete("1.0","end"))
        self.import_msg=tk.StringVar(value="No raw page source is retained in the database.")
        ttk.Label(f,textvariable=self.import_msg,wraplength=850).pack(anchor="w",pady=8)
    def import_paste(self):self.run_import(text_value(self.source))
    def import_file(self):
        p=filedialog.askopenfilename(parent=self.root,filetypes=[("Source files","*.html *.htm *.txt"),("All files","*")])
        if p:
            try:self.run_import(Path(p).read_text(encoding="utf-8",errors="replace"))
            except Exception as e:self.error(e)
    def run_import(self,raw):
        try:
            rows=parse_reviews(raw); a,u=self.store.import_reviews(rows)
            self.import_msg.set(f"Parsed {len(rows)} reviews • {a} new • {u} updated • {len(rows)-a-u} unchanged. Raw source discarded.")
            self.source.delete("1.0","end"); self.refresh_qa(); self.calculate()
        except Exception as e:self.error(e)
    def refresh_qa(self):
        s=self.store.qa_summary()
        self.qa_summary.set(f"{s['n']} imported reviews  |  Average: {s['avg']:.2f}  |  {s['first']} to {s['last']}" if s['n'] else "No reviews imported yet")
        if hasattr(self,"qa_filter"):self.qa_filter["values"]=[""]+self.store.qa_types()
        if hasattr(self,"chart_filter"):self.chart_filter["values"]=[""]+self.store.qa_types()

    def build_charts(self):
        f=self.tabs["QA charts"]
        ttk.Label(f,text="QA performance",style="Title.TLabel").pack(anchor="w")
        bar=ttk.Frame(f); bar.pack(fill="x",pady=6)
        a,b=week_range()
        self.chart_a=tk.StringVar(value=a); self.chart_b=tk.StringVar(value=b); self.chart_type=tk.StringVar()
        for label,var in [("From",self.chart_a),("Through",self.chart_b)]:
            ttk.Label(bar,text=label).pack(side="left"); ttk.Entry(bar,textvariable=var,width=12).pack(side="left",padx=(4,8))
        self.button(bar,"This week",self.chart_week); self.button(bar,"All imported",self.chart_all); self.button(bar,"Update",self.update_charts)
        filterbar=ttk.Frame(f);filterbar.pack(fill="x",pady=4)
        ttk.Label(filterbar,text="Task type (blank = all)").pack(side="left")
        self.chart_filter=ttk.Combobox(filterbar,textvariable=self.chart_type,width=52)
        self.chart_filter.pack(side="left",fill="x",expand=True,padx=8)
        self.chart_filter.bind("<<ComboboxSelected>>",lambda e:self.update_charts())
        self.chart_summary=tk.StringVar(value="Choose a date range.")
        ttk.Label(f,textvariable=self.chart_summary,style="Metric.TLabel",wraplength=820).pack(anchor="w",pady=5)
        self.dist=tk.Canvas(f,bg="white",highlightthickness=1,highlightbackground="#cbd5e1",height=218)
        self.dist.pack(fill="both",expand=True,pady=(3,5))
        self.trend=tk.Canvas(f,bg="white",highlightthickness=1,highlightbackground="#cbd5e1",height=230)
        self.trend.pack(fill="both",expand=True,pady=(3,5))
        self.chart_data=None
        self.dist.bind("<Configure>",lambda e:self.draw_charts())
        self.trend.bind("<Configure>",lambda e:self.draw_charts())
        ttk.Label(f,text="Imported QA reviews only • review date (not submission date) • days without reviews have no score.",wraplength=830).pack(anchor="w")
    def chart_week(self):
        a,b=week_range();self.chart_a.set(a);self.chart_b.set(b);self.update_charts()
    def chart_all(self):
        q=self.store.qa_summary()
        if q["n"]:
            self.chart_a.set(q["first"]);self.chart_b.set(q["last"])
        self.update_charts()
    def update_charts(self):
        try:
            a,b=self.chart_a.get(),self.chart_b.get();t=self.chart_type.get().strip()
            counts=self.store.review_counts(a,b,t);daily=self.store.review_daily(a,b,t)
            self.chart_data=(counts,daily,a,b)
            n=sum(counts.values());avg=sum(k*v for k,v in counts.items())/n if n else None
            self.chart_summary.set(f"{n} reviews  |  Average: {avg:.2f} / 5  |  {len(daily)} review days" if n else "No imported reviews in selected range.")
            self.draw_charts()
        except Exception as e:self.error(e)
    def draw_charts(self):
        if self.chart_data is None:return
        counts,daily,a,b=self.chart_data
        c=self.dist;c.delete("all")
        w,h=c.winfo_width(),c.winfo_height()
        if w<200 or h<80:return
        fg="#17243a";muted="#506078"
        c.create_text(14,15,text="Rating distribution",anchor="nw",fill=fg,font=("TkDefaultFont",12,"bold"))
        n=sum(counts.values());left=145;right=max(left+30,w-100);length=right-left
        colors={5:"#14804a",4:"#73a53a",3:"#d6a12a",2:"#d16b37",1:"#bd404c"}
        step=max(18,(h-45)/5)
        for i,k in enumerate(range(5,0,-1)):
            y=37+i*step; bh=min(20,step-5);val=counts[k]
            c.create_text(14,y+bh/2,text=RATINGS[k],anchor="w",fill=fg)
            c.create_rectangle(left,y,right,y+bh,fill="#e9edf2",outline="")
            if n and val:c.create_rectangle(left,y,left+length*val/n,y+bh,fill=colors[k],outline="")
            c.create_text(right+8,y+bh/2,text=f"{val} ({100*val/n:.1f}%)" if n else "0 (0%)",anchor="w",fill=muted)
        c=self.trend;c.delete("all");w,h=c.winfo_width(),c.winfo_height()
        if w<200 or h<90:return
        c.create_text(14,15,text="Daily average QA score",anchor="nw",fill=fg,font=("TkDefaultFont",12,"bold"))
        if not daily:
            c.create_text(w/2,h/2,text="No review data in this range.",fill=muted)
            return
        x0=42;x1=w-22;y0=44;y1=h-34
        if y1<=y0:return
        first=date.fromisoformat(a);last=date.fromisoformat(b);actual_span=(last-first).days;span=max(1,actual_span)
        for value in range(1,6):
            y=y1-(value-1)*(y1-y0)/4
            c.create_line(x0,y,x1,y,fill="#e1e7ee")
            c.create_text(x0-9,y,text=str(value),anchor="e",fill=muted)
        points=[]
        for row in daily:
            x=(x0+x1)/2 if actual_span==0 else x0+(date.fromisoformat(row["review_date"])-first).days/span*(x1-x0)
            y=y1-(row["avg"]-1)*(y1-y0)/4
            points.extend((x,y))
        if len(points)>2:c.create_line(*points,fill="#2563a0",width=2)
        for i,row in enumerate(daily):
            x,y=points[2*i:2*i+2];r=3
            c.create_oval(x-r,y-r,x+r,y+r,fill="#2563a0",outline="")
            if len(daily)<=7:c.create_text(x,y-8,text=f"{row['avg']:.2f}",anchor="s",fill=fg,font=("TkDefaultFont",9))
        from datetime import timedelta
        ticks=min(5,actual_span+1)
        offsets=sorted(set(round(actual_span*i/max(1,ticks-1)) for i in range(ticks)))
        for off in offsets:
            x=(x0+x1)/2 if actual_span==0 else x0+off/span*(x1-x0)
            c.create_text(x,y1+10,text=(first+timedelta(days=off)).strftime("%b %d"),anchor="n",fill=muted,font=("TkDefaultFont",9))
    def build_analytics(self):
        f=self.tabs["Analytics & bonus"]
        ttk.Label(f,text="Date-range reports",style="Title.TLabel").pack(anchor="w")
        bar=ttk.Frame(f); bar.pack(fill="x",pady=8)
        a,b=week_range(); self.a=tk.StringVar(value=a); self.b=tk.StringVar(value=b); self.qtype=tk.StringVar()
        for title,var in [("From",self.a),("Through",self.b)]:
            ttk.Label(bar,text=title).pack(side="left"); ttk.Entry(bar,width=12,textvariable=var).pack(side="left",padx=5)
        self.button(bar,"This week",self.this_week); self.button(bar,"Run report",self.calculate)
        self.report_text=tk.StringVar(); ttk.Label(f,textvariable=self.report_text,justify="left",wraplength=820).pack(anchor="w",pady=8)
        qa=ttk.LabelFrame(f,text="QA by review date • bonus estimate",padding=10); qa.pack(fill="both",expand=True)
        filterrow=ttk.Frame(qa); filterrow.pack(fill="x",pady=(0,6))
        ttk.Label(filterrow,text="QA task filter (blank = all)").pack(side="left")
        self.qa_filter=ttk.Combobox(filterrow,textvariable=self.qtype,width=55); self.qa_filter.pack(side="left",padx=8,fill="x",expand=True)
        table=ttk.Frame(qa); table.pack(anchor="w",fill="x")
        for i,s in enumerate(["Rating","Count","Bonus / review ($)","Amount"]):ttk.Label(table,text=s).grid(row=0,column=i,sticky="w",padx=(0,20))
        self.counts={}; self.amounts={}; self.bonus_rates={}
        for r,score in enumerate(range(5,0,-1),1):
            self.counts[score]=tk.StringVar(value="—"); self.amounts[score]=tk.StringVar(value="—"); self.bonus_rates[score]=tk.StringVar(value="")
            ttk.Label(table,text=RATINGS[score]).grid(row=r,column=0,sticky="w",pady=4)
            ttk.Label(table,textvariable=self.counts[score]).grid(row=r,column=1,sticky="w")
            ttk.Entry(table,textvariable=self.bonus_rates[score],width=14).grid(row=r,column=2,sticky="w")
            ttk.Label(table,textvariable=self.amounts[score]).grid(row=r,column=3,sticky="w")
        self.bonus_total=tk.StringVar(value="Run a report to calculate QA counts.")
        self.button(qa,"Calculate bonus",self.calculate_bonus)
        ttk.Label(qa,textvariable=self.bonus_total,style="Metric.TLabel",wraplength=760).pack(anchor="w",pady=8)
        ttk.Label(qa,text="Only imported reviews are counted. Review date is not submission date. Bonus formula here is per rating; additional eligibility rules are not applied.",wraplength=760).pack(anchor="w")
        self.last_counts=None; self.last_filter=None
    def this_week(self):
        a,b=week_range(); self.a.set(a); self.b.set(b); self.calculate()
    def calculate(self):
        self.last_counts=None
        try:
            a,b=self.a.get(),self.b.get()
            counts=self.store.review_counts(a,b,self.qtype.get().strip()); self.last_counts=counts
            ts=[t for t in self.store.tasks() if a<=t["date"]<=b]
            ms=[metrics(t) for t in ts]; known=[m for m in ms if m["earnings"] is not None]
            actual=sum(m["actual"] for m in ms); earn=sum(m["earnings"] for m in known); known_actual=sum(m["actual"] for m in known)
            qa_n=sum(counts.values()); avg=sum(k*v for k,v in counts.items())/qa_n if qa_n else None
            summary=(f"Saved tasks: {len(ts)}   |   Actual time: {clock(actual)}   |   AHT: {clock(actual/len(ts)) if ts else '—'}\n"
                     f"Known billable: {clock(sum(m['billable'] for m in ms if m['billable'] is not None))}   |   Estimated pay: {money(earn)}   |   Effective rate*: {money(earn*3600/known_actual if known_actual else None)}\n"
                     f"{len(ts)-len(known)} tasks missing cap or rate. *Based on tasks with known pay.\n"
                     + (f"QA reviews: {qa_n}   |   Average: {avg:.2f}" if avg is not None else "No imported QA reviews in range."))
            self.report_text.set(summary)
            for k,v in self.counts.items():v.set(str(counts[k])); self.amounts[k].set("—")
            self.bonus_total.set("Enter bonus rates and click Calculate bonus.")
            return True
        except Exception as e:self.error(e); return False
    def calculate_bonus(self):
        try:
            if not self.calculate():return
            if self.last_counts is None:return
            total=0
            for k in RATINGS:
                r=number(self.bonus_rates[k].get()) or 0
                subtotal=r*self.last_counts[k];total+=subtotal;self.amounts[k].set(money(subtotal))
            self.bonus_total.set(f"Estimated bonus for selected range: {money(total)}")
        except Exception as e:self.error(e)

    def build_settings(self):
        f=self.tabs["Settings"]
        ttk.Label(f,text="Task type defaults",style="Title.TLabel").pack(anchor="w")
        ttk.Label(f,text="Select an existing row or enter a new project/category/type. Blank cap and rate mean unknown. Saving defaults will not change historical tasks.",wraplength=820).pack(anchor="w",pady=8)
        self.settings_tree=ttk.Treeview(f,columns=("p","c","t","cap","rate"),show="headings",height=10)
        for k,title,w in [("p","Project",130),("c","Category",100),("t","Task type ID",460),("cap","Billable time cap",105),("rate","Rate",70)]:
            self.settings_tree.heading(k,text=title); self.settings_tree.column(k,width=w)
        self.settings_tree.pack(fill="both",expand=True); self.settings_tree.bind("<<TreeviewSelect>>",self.pick_setting)
        form=ttk.Frame(f); form.pack(fill="x",pady=8); form.columnconfigure(1,weight=1)
        self.cfg={k:tk.StringVar() for k in ["project","category","task_type","cap","rate"]}
        for i,(k,lab) in enumerate([("project","Project"),("category","Category"),("task_type","Task type ID"),("cap","Billable time cap (H:MM:SS)"),("rate","Hourly rate ($)")]):
            self.field(form,i,lab,self.cfg[k])
        row=ttk.Frame(f); row.pack(fill="x")
        self.button(row,"Save defaults / Add type",self.save_settings); self.button(row,"Delete selected default",self.delete_setting); self.button(row,"Backup database & files",self.backup)
        ttk.Label(f,text=f"Storage: {self.store.root}",wraplength=820).pack(anchor="w",pady=8)
        if EASTERN is None:ttk.Label(f,text="Eastern timezone database unavailable: using computer local timezone.").pack(anchor="w")
    def refresh_settings(self):
        self.settings_tree.delete(*self.settings_tree.get_children())
        self.config_rows=self.store.configs()
        for i,r in enumerate(self.config_rows):
            self.settings_tree.insert("","end",iid=str(i),values=(r["project"],r["category"],r["task_type"],clock(r["cap"]),money(r["rate"])))
        self.refresh_type_lists()
    def pick_setting(self,e=None):
        sel=self.settings_tree.selection()
        if not sel:return
        r=self.config_rows[int(sel[0])]
        for k,v in self.cfg.items():v.set(clock(r[k]) if k=="cap" and r[k] is not None else "" if r[k] is None else str(r[k]))
    def save_settings(self):
        try:
            self.store.set_config(*(self.cfg[k].get().strip() for k in ["project","category","task_type"]),parse_clock(self.cfg["cap"].get()),number(self.cfg["rate"].get()))
            self.refresh_settings(); self.report("Defaults saved. Existing task snapshots unchanged.")
        except Exception as e:self.error(e)
    def delete_setting(self):
        sel=self.settings_tree.selection()
        if len(sel)!=1:
            messagebox.showinfo("Select a task type","Select one saved default from the settings table.",parent=self.root)
            return
        r=self.config_rows[int(sel[0])]
        prompt=(f"Remove this task type default?\n\n{r['project']} / {r['category']}\n{r['task_type']}\n\n"
                "This removes it from future dropdown choices. Existing tasks, QA records, screenshots and captured cap/rate values will not change.")
        if not messagebox.askyesno("Delete task type default",prompt,parent=self.root):return
        try:
            removed=self.store.delete_config(r["project"],r["category"],r["task_type"])
            for key in ("task_type","cap","rate"):self.cfg[key].set("")
            self.refresh_settings()
            self.report("Task type default removed. Historical records unchanged." if removed else "Default no longer exists.")
        except Exception as e:self.error(e)
    def backup(self):
        p=filedialog.askdirectory(parent=self.root,title="Choose backup parent folder")
        if not p:return
        try:
            import sqlite3
            from datetime import datetime
            self.sync(); self.store.save_draft(self.task)
            dst=Path(p).resolve()/("TaskTracker-backup-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
            if self.store.root==dst or self.store.root in dst.parents:raise ValueError("Choose a folder outside the tracker data folder.")
            dst.mkdir()
            with sqlite3.connect(dst/"tracker.sqlite3") as conn:self.store.db.backup(conn)
            for folder in ("tasks","deleted_tasks"):
                if (self.store.root/folder).exists():shutil.copytree(self.store.root/folder,dst/folder)
            self.report("Backup saved: "+str(dst))
        except Exception as e:self.error(e)
    def on_tab(self):
        t=self.nb.tab(self.nb.select(),"text")
        if t=="Task history":self.refresh_history()
        if t=="QA import":self.refresh_qa()
        if t=="QA charts":self.refresh_qa();self.update_charts()
        if t=="Analytics & bonus":self.refresh_qa(); self.calculate()
        if t=="Settings":self.refresh_settings()

def main():
    parser=argparse.ArgumentParser(description="Local standalone Task Tracker")
    parser.add_argument("--data-dir",default=str(Path.home()/"TaskTrackerData"),help="Local data folder")
    args=parser.parse_args()
    root=tk.Tk(); store=Store(args.data_dir); App(root,store); root.mainloop()

if __name__=="__main__":main()
