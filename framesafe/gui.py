"""Local desktop interface; filesystem work runs off the UI thread."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading, queue, time
from pathlib import Path
from .core import copy_tree, write_report, VERSION, TransferError

def main():
    root=tk.Tk()
    root.title(f"FrameSafe {VERSION} | Verified media transfer")
    root.geometry("820x480")
    root.minsize(660,420)
    frm=ttk.Frame(root,padding=24); frm.pack(fill="both",expand=True)
    frm.columnconfigure(1,weight=1)
    ttk.Label(frm,text="FrameSafe",font=("Segoe UI",26,"bold")).grid(row=0,column=0,columnspan=3,sticky="w")
    ttk.Label(frm,text="COPY  •  VERIFY  •  PRESERVE",font=("Segoe UI",11)).grid(row=1,column=0,columnspan=3,sticky="w",pady=(2,20))
    entries=[]
    for i,label in enumerate(("Source card/folder","Destination folder"),2):
        var=tk.StringVar(); entries.append(var)
        ttk.Label(frm,text=label).grid(row=i,column=0,sticky="w",pady=7,padx=(0,12))
        ttk.Entry(frm,textvariable=var).grid(row=i,column=1,sticky="ew")
        ttk.Button(frm,text="Browse…",command=lambda v=var: v.set(filedialog.askdirectory() or v.get())).grid(row=i,column=2,padx=(10,0))
    status=tk.StringVar(value="Choose two separate folders. Source is read-only; existing files never overwritten.")
    ttk.Label(frm,textvariable=status,wraplength=730).grid(row=4,column=0,columnspan=3,sticky="w",pady=(20,8))
    bar=ttk.Progressbar(frm,maximum=100); bar.grid(row=5,column=0,columnspan=3,sticky="ew")
    detail=tk.StringVar(value="0 files verified")
    ttk.Label(frm,textvariable=detail).grid(row=6,column=0,columnspan=3,sticky="w",pady=6)
    notices=tk.Text(frm,height=6,wrap="word",state="disabled"); notices.grid(row=7,column=0,columnspan=3,sticky="nsew",pady=8)
    frm.rowconfigure(7,weight=1)
    channel=queue.Queue(); stop=threading.Event(); state={"worker":None,"report":None}
    latest_progress={"value":None}
    def append(msg):
        notices.configure(state="normal"); notices.insert("end",msg+"\n"); notices.see("end"); notices.configure(state="disabled")
    def start():
        if not all(v.get().strip() for v in entries):
            messagebox.showerror("FrameSafe","Select a source and destination first."); return
        source,dest=[v.get().strip() for v in entries]
        if not messagebox.askokcancel("Confirm copy",f"Copy contents of:\n{source}\n\nTo:\n{dest}\n\nNo existing files will be overwritten or source files deleted."):
            return
        stop.clear(); state["report"]=None; bar["value"]=0; status.set("Scanning source…")
        run.config(state="disabled"); cancel.config(state="normal"); save.config(state="disabled")
        def worker():
            try:
                last=[0.0]
                def event(p):
                    now=time.monotonic()
                    if p["phase"] in ("verified","failed","cancelled") or now-last[0]>=0.1:
                        last[0]=now; channel.put(("progress",p))
                result=copy_tree(source,dest,cancel=stop.is_set,progress=event)
                channel.put(("done",result))
            except Exception as exc:
                channel.put(("error",str(exc)))
        state["worker"]=threading.Thread(target=worker,daemon=False); state["worker"].start()
    def save_report():
        p=filedialog.asksaveasfilename(defaultextension=".json",initialfile="FrameSafe-report.json",confirmoverwrite=True,filetypes=[("JSON audit","*.json")])
        if p:
            try: write_report(state["report"],p); append("Report saved.")
            except (OSError,TransferError) as e: messagebox.showerror("Report not saved",str(e))
    run=ttk.Button(frm,text="Start verified transfer",command=start)
    run.grid(row=8,column=0,sticky="w",pady=10)
    cancel=ttk.Button(frm,text="Stop safely",command=stop.set,state="disabled"); cancel.grid(row=8,column=1,sticky="w",padx=15)
    save=ttk.Button(frm,text="Save audit report",command=save_report,state="disabled"); save.grid(row=8,column=2)
    def poll():
        try:
            while True:
                kind,data=channel.get_nowait()
                if kind=="progress":
                    total=data["total_bytes"]; n=data["verified_files"]; count=data["total_files"]
                    bar["value"]=100*data["verified_bytes"]/total if total else (100*n/count if count else 0)
                    status.set(f'{data["phase"].capitalize()} — {data["file"]}')
                    detail.set(f'{n}/{count} files verified • {data["verified_bytes"]:,} / {total:,} bytes')
                else:
                    run.config(state="normal"); cancel.config(state="disabled")
                    if kind=="done":
                        state["report"]=data; save.config(state="normal")
                        status.set(data["status"].upper())
                        if data["status"]=="verified": bar["value"]=100
                        append(data["error"] or f'All {data["total_files"]} files verified. Save the audit before removing the card.')
                    else: status.set("ERROR"); append(data)
        except queue.Empty: pass
        root.after(100,poll)
    def close():
        w=state["worker"]
        if w and w.is_alive():
            if messagebox.askyesno("Transfer running","Stop safely and wait for the current transfer to exit?"):
                stop.set(); status.set("Stopping safely…"); root.after(200,wait_close)
        else: root.destroy()
    def wait_close():
        if state["worker"] and state["worker"].is_alive(): root.after(200,wait_close)
        else: root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    poll(); root.mainloop()
    return 0
