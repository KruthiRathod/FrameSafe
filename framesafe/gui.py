"""Deck 84 desktop shell. The transfer engine remains independent of the UI."""
import base64
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from .core import copy_tree, write_report, VERSION, TransferError
from .preview import thumbnail

ASSETS = Path(__file__).parent / "assets"
BG="#080f18"; PANEL="#111f2d"; EDGE="#435666"; SILVER="#a6bbc7"
CYAN="#46d8ff"; MUTED="#90adbe"; WHITE="#e9f6ff"; GREEN="#46ecae"; RED="#ff6e78"

def blend(a,b,t):
    a=tuple(int(a[i:i+2],16) for i in (1,3,5))
    b=tuple(int(b[i:i+2],16) for i in (1,3,5))
    return "#"+"".join(f"{int(x*(1-t)+y*t):02x}" for x,y in zip(a,b))

def metal(canvas):
    """Draw a bevel and blue seam on the existing native header surface."""
    w=max(canvas.winfo_width(),1); h=max(canvas.winfo_height(),1)
    canvas.delete("metal")
    for y in range(h):
        t=y/max(1,h-1)
        color=blend("#34495b","#101e2b",min(t*2,1)) if t<=.50 else blend("#101e2b","#2b4051",(t-.5)*2)
        canvas.create_line(0,y,w,y,fill=color,tags="metal")
    canvas.create_line(0,1,w,1,fill=SILVER,width=2,tags="metal")
    canvas.create_line(0,h-3,w,h-3,fill=CYAN,tags="metal")
    canvas.tag_lower("metal")

def main():
    root=tk.Tk()
    root.title(f"FrameSafe {VERSION} | Verified media transfer")
    root.geometry("1110x690"); root.minsize(960,650); root.configure(bg=BG)
    style=ttk.Style(root); style.theme_use("clam")
    style.configure("TFrame",background=BG)
    style.configure("Panel.TFrame",background=PANEL)
    style.configure("TLabel",background=BG,foreground=WHITE,font=("Segoe UI",10))
    style.configure("Panel.TLabel",background=PANEL,foreground=WHITE,font=("Segoe UI",10))
    style.configure("Muted.TLabel",background=PANEL,foreground=MUTED,font=("Segoe UI",9))
    style.configure("TButton",background="#1a3447",foreground=WHITE,bordercolor=EDGE,lightcolor="#5b788a",darkcolor="#0a1620",padding=(12,8),font=("Segoe UI",10,"bold"))
    style.map("TButton",background=[("active","#25495d"),("disabled","#16222b")],foreground=[("disabled","#667b87")])
    style.configure("Primary.TButton",background="#164e58",foreground="#e6fbff",bordercolor=CYAN,lightcolor="#73e5fb",darkcolor="#0d3039")
    style.map("Primary.TButton",background=[("active","#216c74"),("disabled","#172831")])
    style.configure("TEntry",fieldbackground="#07121d",foreground=WHITE,insertcolor=WHITE,bordercolor=EDGE,lightcolor="#253c4c",darkcolor="#0a1018",padding=8)
    style.map("TEntry",fieldbackground=[("disabled","#18232c")],foreground=[("disabled",MUTED)])
    style.configure("Copy.Horizontal.TProgressbar",troughcolor="#060e16",background=CYAN,lightcolor="#83ebff",darkcolor="#1787af",bordercolor=EDGE,thickness=14)
    style.configure("Verify.Horizontal.TProgressbar",troughcolor="#060e16",background=GREEN,lightcolor="#adffde",darkcolor="#16946a",bordercolor=EDGE,thickness=14)
    style.configure("Total.Horizontal.TProgressbar",troughcolor="#060e16",background="#71a8e8",lightcolor="#a5d7ff",darkcolor="#345c85",bordercolor=EDGE,thickness=12)

    # Icon assets include exact multiresolution ICO and transparent PNG.
    try:
        icon=tk.PhotoImage(file=str(ASSETS/"framesafe.png")); root.iconphoto(True,icon)
        if os.name=="nt": root.iconbitmap(str(ASSETS/"framesafe.ico"))
    except tk.TclError: icon=None
    outer=tk.Frame(root,bg=EDGE,highlightbackground=SILVER,highlightthickness=1)
    outer.pack(fill="both",expand=True,padx=12,pady=12)
    shell=tk.Frame(outer,bg=BG); shell.pack(fill="both",expand=True,padx=3,pady=3)
    header=tk.Canvas(shell,bg=PANEL,height=84,highlightthickness=0)
    header.pack(fill="x")
    # Keep the scaled Tk image handle alive.
    if icon:
        header.icon_small=icon.subsample(4,4)
        header.create_image(41,42,image=header.icon_small,anchor="center",tags="heading")
    header.create_text(81,30,anchor="w",fill=WHITE,text="FrameSafe",font=("Segoe UI",25,"bold"),tags="heading")
    header.create_text(83,59,anchor="w",fill=CYAN,text=f"VERIFIED MEDIA TRANSFER   /   {VERSION}",font=("Segoe UI",10,"bold"),tags="heading")
    header_right=header.create_text(850,43,text="DECK 84  /  FILE TRANSFER",anchor="e",fill=MUTED,font=("Segoe UI",10,"bold"),tags="heading")
    def resize_header(event):
        metal(header)
        header.coords(header_right,event.width-22,43)
    header.bind("<Configure>",resize_header)

    main_frame=tk.Frame(shell,bg=BG); main_frame.pack(fill="both",expand=True,padx=14,pady=14)
    main_frame.columnconfigure(0,weight=3); main_frame.columnconfigure(1,weight=2); main_frame.rowconfigure(0,weight=1)
    def well(parent,col,weight):
        rim=tk.Frame(parent,bg=EDGE,highlightbackground="#7593a5",highlightthickness=1)
        rim.grid(row=0,column=col,sticky="nsew",padx=(0,8) if col==0 else (8,0))
        frame=tk.Frame(rim,bg=PANEL)
        frame.pack(fill="both",expand=True,padx=3,pady=3)
        tk.Frame(frame,bg=CYAN,height=2).pack(fill="x")
        return frame
    left=well(main_frame,0,3); right=well(main_frame,1,2)
    control=ttk.Frame(left,style="Panel.TFrame",padding=16); control.pack(fill="both",expand=True)
    control.columnconfigure(0,weight=1); control.rowconfigure(11,weight=1)
    ttk.Label(control,text="01  SOURCE & DESTINATION",style="Panel.TLabel",font=("Segoe UI",12,"bold")).grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,8))
    entries=[]; widgets=[]
    for row,label in [(1,"SOURCE CARD  /  FOLDER"),(3,"DESTINATION FOLDER")]:
        var=tk.StringVar(); entries.append(var)
        ttk.Label(control,text=label,style="Muted.TLabel").grid(row=row,column=0,columnspan=2,sticky="w",pady=(3,4))
        e=ttk.Entry(control,textvariable=var); e.grid(row=row+1,column=0,sticky="ew",pady=(0,8))
        browse=ttk.Button(control,text="Browse",command=lambda v=var:v.set(filedialog.askdirectory() or v.get()))
        browse.grid(row=row+1,column=1,padx=(8,0),sticky="ew",pady=(0,8))
        widgets.extend((e,browse))
    status=tk.StringVar(value="READY  /  SELECT FOLDERS")
    status_label=tk.Label(control,textvariable=status,bg="#09131e",fg=CYAN,font=("Segoe UI",11,"bold"),anchor="w",padx=10,pady=8,wraplength=560)
    status_label.grid(row=5,column=0,columnspan=2,sticky="ew",pady=(9,8))
    copy_label=tk.StringVar(value="COPY  /  WAITING")
    verify_label=tk.StringVar(value="VERIFY  /  WAITING")
    for row,label,sty in [(6,copy_label,"Copy.Horizontal.TProgressbar"),(8,verify_label,"Verify.Horizontal.TProgressbar")]:
        ttk.Label(control,textvariable=label,style="Muted.TLabel").grid(row=row,column=0,columnspan=2,sticky="w",pady=(3,4))
        b=ttk.Progressbar(control,style=sty,maximum=100); b.grid(row=row+1,column=0,columnspan=2,sticky="ew",pady=(0,3))
        if row==6: copy_bar=b
        else: verify_bar=b
    detail=tk.StringVar(value="0 files verified  ·  0 bytes")
    ttk.Label(control,textvariable=detail,style="Panel.TLabel").grid(row=10,column=0,columnspan=2,sticky="w",pady=(8,2))
    log=tk.Text(control,height=4,wrap="word",state="disabled",bg="#07121d",fg=WHITE,insertbackground=WHITE,borderwidth=0,highlightthickness=1,highlightbackground=EDGE,font=("Consolas",9))
    log.grid(row=11,column=0,columnspan=2,sticky="nsew",pady=(5,10))
    def append(text):
        log.config(state="normal"); log.insert("end",text+"\n"); log.see("end"); log.config(state="disabled")

    preview_panel=ttk.Frame(right,style="Panel.TFrame",padding=16); preview_panel.pack(fill="both",expand=True)
    ttk.Label(preview_panel,text="02  CURRENT MEDIA",style="Panel.TLabel",font=("Segoe UI",12,"bold")).pack(anchor="w",pady=(0,8))
    preview_canvas=tk.Canvas(preview_panel,bg="#050a10",width=384,height=216,highlightthickness=2,highlightbackground=EDGE)
    preview_canvas.pack(fill="x")
    def placeholder():
        preview_canvas.delete("all")
        w=max(preview_canvas.winfo_width(),384)
        preview_canvas.create_rectangle(w/2-45,73,w/2+45,140,outline="#55788c",width=2)
        preview_canvas.create_line(w/2-44,85,w/2+44,85,fill="#55788c",width=2)
        preview_canvas.create_text(w/2,106,text="MEDIA",fill=MUTED,font=("Segoe UI",11,"bold"))
        preview_canvas.create_text(w/2,174,text="PREVIEW NOT AVAILABLE",fill="#7893a5",font=("Segoe UI",9))
    placeholder()
    file_var=tk.StringVar(value="No file selected"); size_var=tk.StringVar(value="Awaiting transfer")
    ttk.Label(preview_panel,textvariable=file_var,style="Panel.TLabel",wraplength=380,font=("Segoe UI",11,"bold")).pack(anchor="w",pady=(13,3))
    ttk.Label(preview_panel,textvariable=size_var,style="Muted.TLabel").pack(anchor="w")
    ttk.Label(preview_panel,text="03  VERIFIED TOTAL",style="Panel.TLabel",font=("Segoe UI",12,"bold")).pack(anchor="w",pady=(24,7))
    total_bar=ttk.Progressbar(preview_panel,style="Total.Horizontal.TProgressbar",maximum=100); total_bar.pack(fill="x")
    total_var=tk.StringVar(value="0 / 0 files  ·  0%")
    ttk.Label(preview_panel,textvariable=total_var,style="Muted.TLabel").pack(anchor="w",pady=8)
    ttk.Label(preview_panel,text="Source remains untouched.\nOnly independently verified destination bytes count.",style="Muted.TLabel",wraplength=380,justify="left").pack(anchor="w",pady=(9,0))

    footer=tk.Frame(shell,bg="#142432",highlightthickness=1,highlightbackground=SILVER)
    footer.pack(fill="x",padx=14,pady=(0,12))
    tk.Frame(footer,bg=CYAN,height=1).pack(fill="x")
    footer_row=tk.Frame(footer,bg="#142432"); footer_row.pack(fill="x",padx=12,pady=7)
    plaque=tk.Frame(footer_row,bg="#070b0e",bd=2,relief="sunken",highlightthickness=1,highlightbackground="#8298a5")
    plaque.pack(side="right",padx=6)
    # Original 188x71 source, not edited or retyped.
    try:
        mark=tk.PhotoImage(file=str(ASSETS/"r3d_original.png"))
        tk.Label(plaque,bg="black",image=mark,borderwidth=0).pack()
    except tk.TclError:
        mark=None; tk.Label(plaque,bg="black",fg=MUTED,text="R@3D PSY3NC3").pack(padx=8,pady=8)

    channel=queue.Queue(); requests=queue.Queue(maxsize=1); stop=threading.Event()
    state={"worker":None,"report":None,"source":"","token":0,"file":None}
    def preview_worker():
        while True:
            token,src,name=requests.get()
            data=thumbnail(src,name)
            channel.put(("thumbnail",(token,data)))
    threading.Thread(target=preview_worker,daemon=True).start()
    def request_preview(name,size):
        state["token"]+=1; token=state["token"]
        file_var.set(name); size_var.set(f"{size:,} bytes  /  {Path(name).suffix.upper() or 'FILE'}")
        placeholder()
        try: requests.get_nowait()
        except queue.Empty: pass
        requests.put_nowait((token,state["source"],name))
    def set_enabled(enabled):
        for w in widgets: w.configure(state="normal" if enabled else "disabled")
        run.configure(state="normal" if enabled else "disabled")
        cancel.configure(state="disabled" if enabled else "normal")
    def start():
        if not all(v.get().strip() for v in entries):
            messagebox.showerror("FrameSafe","Select a source and destination first.");return
        source,dest=[v.get().strip() for v in entries]
        if not messagebox.askokcancel("Confirm verified transfer",f"Copy contents of:\n{source}\n\nTo:\n{dest}\n\nNo existing files will be overwritten or source files deleted."): return
        stop.clear();state.update(report=None,source=source,file=None,token=state["token"]+1)
        for bar in (copy_bar,verify_bar,total_bar):bar["value"]=0
        copy_label.set("COPY  /  WAITING");verify_label.set("VERIFY  /  WAITING")
        total_var.set("0 files verified");status.set("SCANNING SOURCE");status_label.config(fg=CYAN)
        set_enabled(False);save.config(state="disabled")
        def worker():
            try:
                previous=[0.0,None]
                def event(p):
                    now=time.monotonic()
                    key=(p["phase"],p["file"])
                    if key!=previous[1] or p["phase"] in ("verified","failed","cancelled") or now-previous[0]>=.12:
                        previous[:]=[now,key];channel.put(("progress",p))
                r=copy_tree(source,dest,cancel=stop.is_set,progress=event)
                channel.put(("done",r))
            except Exception as exc: channel.put(("error",str(exc)))
        state["worker"]=threading.Thread(target=worker,daemon=False);state["worker"].start()
    def save_report():
        p=filedialog.asksaveasfilename(defaultextension=".json",initialfile="FrameSafe-report.json",filetypes=[("JSON audit","*.json")])
        if p:
            try:write_report(state["report"],p);append("Audit report saved.")
            except (OSError,TransferError) as e:messagebox.showerror("Report not saved",str(e))
    run=ttk.Button(footer_row,text="START VERIFIED TRANSFER",style="Primary.TButton",command=start);run.pack(side="left",padx=(0,8))
    cancel=ttk.Button(footer_row,text="STOP SAFELY",command=stop.set,state="disabled");cancel.pack(side="left",padx=8)
    save=ttk.Button(footer_row,text="SAVE AUDIT",command=save_report,state="disabled");save.pack(side="left",padx=8)
    def poll():
        try:
            # Bound UI work per tick even for thousands of tiny files.
            for _ in range(150):
                kind,p=channel.get_nowait()
                if kind=="thumbnail":
                    token,data=p
                    if token==state["token"] and data:
                        try:
                            state["preview_image"]=tk.PhotoImage(data=base64.b64encode(data).decode("ascii"))
                            preview_canvas.delete("all")
                            preview_canvas.create_image(max(preview_canvas.winfo_width(),384)//2,108,image=state["preview_image"],anchor="center")
                        except tk.TclError:placeholder()
                    continue
                if kind=="progress":
                    phase=p["phase"]; name=p["file"]; file_bytes=p["file_bytes"]
                    if name and name!=state["file"]:
                        state["file"]=name
                        copy_bar["value"]=0;verify_bar["value"]=0
                        copy_label.set("COPY  /  WAITING");verify_label.set("VERIFY  /  WAITING")
                        request_preview(name,file_bytes)
                    percentage=100*p["bytes_done"]/file_bytes if file_bytes else 0
                    if phase=="hashing source":verify_label.set(f"SOURCE HASH  /  {percentage:.0f}%")
                    elif phase=="copying":
                        copy_label.set(f"COPY  /  {percentage:.0f}%");copy_bar["value"]=percentage
                    elif phase=="verifying copy":
                        copy_bar["value"]=100;copy_label.set("COPY  /  COMPLETE")
                        verify_label.set(f"VERIFY COPY  /  {percentage:.0f}%");verify_bar["value"]=percentage
                    elif phase=="checking existing":copy_label.set("COPY  /  EXISTING FILE");verify_label.set("VERIFY EXISTING  /  CHECKING")
                    elif phase=="verified" and name:
                        copy_bar["value"]=100;verify_bar["value"]=100;copy_label.set("COPY  /  PRESENT");verify_label.set("VERIFY  /  PASSED")
                        append(f"VERIFIED  {name}")
                    total=p["total_bytes"]; n=p["verified_files"]; count=p["total_files"]
                    percent=100*p["verified_bytes"]/total if total else (100*n/count if count else 0)
                    total_bar["value"]=percent
                    detail.set(f"{p['verified_bytes']:,} / {total:,} verified bytes")
                    total_var.set(f"{n} / {count} files  ·  {percent:.1f}%")
                    if phase not in ("verified","cancelled","failed"):status.set(phase.upper())
                elif kind in ("done","error"):
                    set_enabled(True)
                    if kind=="done":
                        state["report"]=p;save.config(state="normal")
                        status.set(p["status"].upper());status_label.config(fg=GREEN if p["status"]=="verified" else RED)
                        if p["status"]=="verified":total_bar["value"]=100
                        append(p["error"] or f"All {p['total_files']} files verified. Save the audit before removing the card.")
                    else:status.set("ERROR");status_label.config(fg=RED);append(p)
        except queue.Empty:pass
        root.after(100,poll)
    def wait_close():
        if state["worker"] and state["worker"].is_alive():root.after(200,wait_close)
        else:root.destroy()
    def close():
        w=state["worker"]
        if w and w.is_alive():
            if messagebox.askyesno("Transfer running","Stop safely and wait for the current transfer to exit?"):
                stop.set();status.set("STOPPING SAFELY");root.after(200,wait_close)
        else:root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    poll();root.mainloop();return 0
