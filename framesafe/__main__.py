import argparse
import json
import signal
import threading
import sys
from .core import VERSION, copy_tree, write_report, TransferError

def main():
    parser=argparse.ArgumentParser(prog="framesafe",description="Copy a folder without overwriting files; verify SHA-256 after copying.")
    parser.add_argument("source",nargs="?")
    parser.add_argument("destination",nargs="?")
    parser.add_argument("--report",help="New JSON audit report path outside source")
    parser.add_argument("--gui",action="store_true",help="Open graphical app")
    parser.add_argument("--version",action="version",version=VERSION)
    args=parser.parse_args()
    if args.gui or not (args.source or args.destination):
        from .gui import main as gui
        return gui()
    if not args.source or not args.destination:
        parser.error("provide both source and destination")
    stop=threading.Event()
    signal.signal(signal.SIGINT,lambda *_: stop.set())
    def progress(p):
        if p["phase"]=="verified":
            print(f'Verified {p["verified_files"]}/{p["total_files"]}: {p["file"]}',file=sys.stderr)
    result=copy_tree(args.source,args.destination,cancel=stop.is_set,progress=progress)
    if args.report:
        try: write_report(result,args.report)
        except (OSError,TransferError) as e:
            print(f"Report not saved: {e}",file=sys.stderr)
            print(json.dumps(result,indent=2))
            return 2
    print(json.dumps(result,indent=2))
    return {"verified":0,"cancelled":130}.get(result["status"],1)

if __name__=="__main__":
    raise SystemExit(main())
