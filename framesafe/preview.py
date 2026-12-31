"""Optional local, read-only thumbnail decoder. No effect on transfer or QC."""
import os
import shutil
import subprocess
from pathlib import Path

IMAGE_EXTENSIONS={".jpg",".jpeg",".png",".webp",".bmp",".tif",".tiff",".gif"}
VIDEO_EXTENSIONS={".mp4",".mov",".mxf",".mkv",".avi",".mts",".m2ts",".webm",".mpg",".mpeg",".3gp",".wmv"}

def thumbnail(source_root, relative_path, binary=None):
    """Return bounded PNG bytes or None. Never write to media."""
    try:
        root=Path(source_root).resolve(strict=True)
        path=(root/relative_path).resolve(strict=True)
        if not path.is_file() or root not in path.parents:
            return None
        if path.suffix.lower() not in IMAGE_EXTENSIONS|VIDEO_EXTENSIONS:
            return None
        exe=binary or shutil.which("ffmpeg")
        if not exe: return None
        options={}
        if os.name=="nt":
            options["creationflags"]=subprocess.CREATE_NO_WINDOW
        result=subprocess.run(
          [exe,"-nostdin","-v","error","-protocol_whitelist","file,pipe",
           "-threads","1","-i",str(path),"-map","0:v:0","-frames:v","1",
           "-vf","scale=384:216:force_original_aspect_ratio=decrease",
           "-an","-sn","-dn","-f","image2pipe","-vcodec","png","pipe:1"],
          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
          timeout=7,check=False,**options)
        data=result.stdout
        if result.returncode==0 and data[:8]==b"\x89PNG\r\n\x1a\n" and len(data)<=2_000_000:
            return data
    except (OSError,ValueError,subprocess.TimeoutExpired):
        pass
    return None
