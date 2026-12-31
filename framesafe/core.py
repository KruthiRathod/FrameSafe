"""Read-only source, fail-closed, verified media copying."""
from __future__ import annotations
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path
from datetime import datetime, timezone

CHUNK = 1024 * 1024
VERSION = "0.2.0-rc.1"
class TransferError(Exception): pass
class Cancelled(TransferError): pass

def stamp():
    return datetime.now(timezone.utc).isoformat()

def _cancel(cancel):
    if cancel and cancel():
        raise Cancelled("Transfer cancelled; verified files kept.")

def _plain(path: Path, directory=False):
    """Reject symbolic links, Windows reparse points, and special files."""
    s = path.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024):
        raise TransferError(f"Links/reparse points are not supported: {path}")
    if directory and not stat.S_ISDIR(s.st_mode):
        raise TransferError(f"Not a directory: {path}")
    if not directory and not stat.S_ISREG(s.st_mode):
        raise TransferError(f"Not a regular file: {path}")
    return s

def _existing(path):
    return os.path.lexists(path)

def _ancestors(path):
    for p in reversed((path, *path.parents)):
        if _existing(p):
            _plain(p, True)

def _signature(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)

def _file_snapshot(path):
    """Use open-file metadata consistently, particularly on Windows.

    Directory-entry timestamps can lag handle timestamps immediately after a
    write. Check the path type separately, then compare only handle metadata.
    """
    _plain(path)
    with path.open('rb') as handle:
        s = os.fstat(handle.fileno())
        if not stat.S_ISREG(s.st_mode):
            raise TransferError(f"Not a regular file: {path}")
        return s

def _digest(path, cancel=None, on_bytes=None):
    before = _file_snapshot(path)
    h = hashlib.sha256()
    with path.open('rb') as f:
        if _signature(os.fstat(f.fileno())) != _signature(before):
            raise TransferError(f"File changed before reading: {path}")
        while True:
            _cancel(cancel)
            block = f.read(CHUNK)
            if not block: break
            h.update(block)
            if on_bytes: on_bytes(len(block))
        if _signature(os.fstat(f.fileno())) != _signature(before):
            raise TransferError(f"File changed during reading: {path}")
    if _signature(_file_snapshot(path)) != _signature(before):
        raise TransferError(f"File changed after reading: {path}")
    return h.hexdigest(), before

def _scan(source):
    dirs, files = [], []
    def fail(exc):
        raise exc
    for directory, sub, names in os.walk(source, followlinks=False, onerror=fail):
        directory = Path(directory)
        _plain(directory, True)
        sub.sort(); names.sort()
        for d in sub:
            path = directory / d
            _plain(path, True)
            dirs.append(path.relative_to(source))
        for n in names:
            path = directory / n
            s = _file_snapshot(path)
            files.append((path.relative_to(source), s.st_size, _signature(s)))
    return dirs, files

def _ensure_dir(path):
    _ancestors(path)
    path.mkdir(parents=True, exist_ok=True)
    _ancestors(path)

def _publish(tmp, dest):
    # Hardlink publishes atomically without overwriting. On Windows rename
    # also fails if destination exists; useful on filesystems without links.
    try:
        os.link(tmp, dest)
    except OSError as exc:
        if os.name == 'nt' and not _existing(dest):
            os.rename(tmp, dest)
        else:
            raise TransferError(f"Cannot safely publish without overwriting: {dest}: {exc}") from exc

def copy_tree(source, destination, *, cancel=None, progress=None):
    """Copy source directory contents. No source writes, no overwrites.
    Existing identical files are verified and skipped. Returns audit report.
    A non-success result retains completed files, not unverified temp data.
    """
    source = Path(os.path.abspath(os.fspath(source)))
    destination = Path(os.path.abspath(os.fspath(destination)))
    report = {"version": VERSION, "algorithm":"sha256", "started_utc":stamp(),
              "source":str(source), "destination":str(destination), "status":"failed",
              "files":[], "total_files":0, "total_bytes":0, "verified_bytes":0, "error":None}
    def emit(phase, name="", bytes_done=0, size=0):
        if progress:
            progress({"phase":phase, "file":name, "bytes_done":bytes_done, "file_bytes":size,
                      "verified_bytes":report["verified_bytes"], "total_bytes":report["total_bytes"],
                      "verified_files":sum(f["status"] in ("copied","already_verified") for f in report["files"]),
                      "total_files":report["total_files"]})
    try:
        _ancestors(source)
        _plain(source, True)
        _ancestors(destination)
        src_real = source.resolve(strict=True)
        dst_real = destination.resolve(strict=False)
        if src_real == dst_real or src_real in dst_real.parents or dst_real in src_real.parents:
            raise TransferError("Source and destination must be separate, non-nested directories.")
        emit("scanning")
        dirs, files = _scan(source)
        report["total_files"] = len(files)
        report["total_bytes"] = sum(x[1] for x in files)
        # Detect unsupported directory conflicts before copying.
        for rel in dirs:
            target = destination / rel
            if _existing(target): _plain(target, True)
        _cancel(cancel)
        _ensure_dir(destination)
        for rel in dirs:
            _cancel(cancel)
            _ensure_dir(destination / rel)
        for rel, size, signature in files:
            _cancel(cancel)
            src, dest = source / rel, destination / rel
            _ancestors(src.parent); _ancestors(dest.parent)
            name = rel.as_posix()
            record = {"path":name,"bytes":size,"sha256":None,"status":"failed"}
            report["files"].append(record)
            tmp = None
            try:
                if _signature(_file_snapshot(src)) != signature:
                    raise TransferError(f"Source changed since scanning: {name}")
                emit("hashing source", name, 0, size)
                counter = 0
                def source_progress(n):
                    nonlocal counter
                    counter += n
                    emit("hashing source", name, counter, size)
                expected, original = _digest(src, cancel, source_progress)
                record["sha256"] = expected
                if _signature(original) != signature:
                    raise TransferError(f"Source changed since scanning: {name}")
                if _existing(dest):
                    emit("checking existing", name, 0, size)
                    actual, info = _digest(dest, cancel)
                    if info.st_size != size or actual != expected:
                        raise TransferError(f"Destination conflict (not overwritten): {name}")
                    if _signature(_file_snapshot(src)) != signature:
                        raise TransferError(f"Source changed: {name}")
                    record["status"] = "already_verified"
                else:
                    fd, rawpath = tempfile.mkstemp(prefix=".framesafe-",suffix=".part",dir=dest.parent)
                    tmp = Path(rawpath)
                    copied = 0
                    with os.fdopen(fd,"wb") as output, src.open("rb") as input_file:
                        if _signature(os.fstat(input_file.fileno())) != signature:
                            raise TransferError(f"Source changed: {name}")
                        while True:
                            _cancel(cancel)
                            block=input_file.read(CHUNK)
                            if not block: break
                            output.write(block)
                            copied+=len(block)
                            emit("copying",name,copied,size)
                        if _signature(os.fstat(input_file.fileno())) != signature:
                            raise TransferError(f"Source changed during copy: {name}")
                        output.flush()
                        os.fsync(output.fileno())
                    counter=0
                    def verify_progress(n):
                        nonlocal counter
                        counter+=n
                        emit("verifying copy",name,counter,size)
                    actual, info = _digest(tmp,cancel,verify_progress)
                    if copied != size or info.st_size != size or actual != expected:
                        raise TransferError(f"Checksum/size mismatch: {name}")
                    if _signature(_file_snapshot(src)) != signature:
                        raise TransferError(f"Source changed after copy: {name}")
                    _cancel(cancel)
                    # Preserve timestamps, but not source read-only permissions.
                    os.utime(tmp,ns=(original.st_atime_ns, original.st_mtime_ns))
                    _publish(tmp,dest)
                    record["status"]="copied"
                report["verified_bytes"]+=size
                emit("verified",name,size,size)
            except Cancelled:
                record["status"]="cancelled"
                raise
            finally:
                if tmp is not None and _existing(tmp):
                    tmp.unlink()
        # Re-scan to detect new/removed or modified source files during the run.
        final_dirs, final_files = _scan(source)
        if final_dirs != dirs or final_files != files:
            raise TransferError("Source tree changed during transfer; rerun after it is stable.")
        report["status"]="verified"
    except Cancelled as exc:
        report["status"]="cancelled"; report["error"]=str(exc)
    except (TransferError,OSError) as exc:
        report["error"]=str(exc)
    report["finished_utc"]=stamp()
    emit(report["status"])
    return report

def write_report(report, path):
    # Exclusive file creation: never overwrite another report.
    path = Path(path)
    parent = Path(os.path.abspath(os.fspath(path.parent)))
    # Report must not be written into source/card or through links.
    _ancestors(parent)
    src = Path(report["source"]).resolve(strict=False)
    target = parent.resolve(strict=False) / path.name
    if target == src or src in target.parents:
        raise TransferError("Report cannot be written inside the source.")
    with (parent / path.name).open('x', encoding='utf-8') as f:
        json.dump(report,f,indent=2,ensure_ascii=False); f.write('\n')
        f.flush(); os.fsync(f.fileno())
    return parent / path.name
