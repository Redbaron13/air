"""Extract default IVID aliases from the selected video stream and retain true PTS."""
from bisect import bisect_left
import json
from pathlib import Path
import subprocess

from engine import sha
from workflows import finished,output,verified


def render(root,c,params,folder,jid):
    source=finished(c,params["render"],"render")
    if not source["name"].endswith(".mp4"):raise ValueError("Select a completed video rendition.")
    job=c.execute("SELECT params FROM jobs WHERE id=?",(params["render"],)).fetchone()
    op=json.loads(job[0])
    path=root/"objects"/op["digest"][:2]/op["digest"]
    verified(path,op["digest"])
    # Bound frame-index memory and decoder time. Very long footage requires segmentation.
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0",
        "-show_entries","stream=index,time_base,duration:format=duration","-of","json",str(path)],timeout=30))
    stream=info["streams"][0]
    duration=float(stream.get("duration") or info["format"]["duration"])
    if not 0<duration<=3600:raise ValueError("Frame indexing supports up to one hour. Segment a working copy first.")
    raw=subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_frames",
        "-show_entries","frame=best_effort_timestamp,best_effort_timestamp_time","-of","compact=p=0:nk=0",str(path)],timeout=300)
    frames=[]
    for line in raw.decode().splitlines():
        fields=dict(part.split("=",1) for part in line.split("|") if "=" in part)
        if fields.get("best_effort_timestamp_time") not in (None,"N/A"):
            frames.append((float(fields["best_effort_timestamp_time"]),int(fields["best_effort_timestamp"])))
    if not frames:raise ValueError("No video presentation timestamps. Inspect the source stream.")
    times=[f[0]-frames[0][0] for f in frames]
    requests={0:duration*.1,3:5,4:10,7:30,9:60,20:0,25:duration*.5,29:duration*.9}
    unique={};aliases=[]
    for code,seconds in requests.items():
        if seconds>=duration:continue
        index=min(bisect_left(times,seconds),len(frames)-1)
        if index not in unique:
            filename=f"{source['webid']}_IV{code:02}_1920w.webp"
            subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-i",str(path),"-map","0:v:0","-vf",
                f"select=eq(n\\,{index}),scale=w='min(iw,1920)':h=-2","-frames:v","1","-map_metadata","-1",str(folder/filename)],check=True,timeout=300)
            unique[index]=(filename,sha(folder/filename))
        filename,digest=unique[index]
        aliases.append({"ivid":f"{source['webid']}_IV{code:02}","requested_s":seconds,"frame_index":index,
                        "pts":frames[index][1],"time_base":stream["time_base"],"stream":stream["index"],"name":filename,"sha256":digest})
    return {"webid":source["webid"],"parent_sha256":op["digest"],"frames":aliases,"distinct_files":len(unique)}
