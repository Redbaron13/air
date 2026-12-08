"""Render the chart from the recorded wall-clock measurements."""
import json
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np

project=Path(__file__).resolve().parents[1]/"docs/AIRFILE"
runs=[json.loads((project/"results"/name).read_text()) for name in ("operator-1204.json","operator-4004.json")]
keys=["stage","ingest","protect","restore","state_snapshot","state_restore"]
names=["Stage and hash","Ingest and route","Verify backup copy","Archive restore¹","Snapshot full state","Restore full state"]
rows=np.arange(len(keys));fig,ax=plt.subplots(figsize=(9.6,5.2))
fig.patch.set_facecolor("#f6f8f5");ax.set_facecolor("#f6f8f5")
for i,(run,color) in enumerate(zip(runs,["#669b90","#174d46"])):
    values=[run["seconds"][k] for k in keys]
    bars=ax.barh(rows+(i-.5)*.34,values,.31,color=color,label=f'{run["counts"]["input_files"]:,} files / {run["large_file_mib"]} MiB fixture')
    ax.bar_label(bars,labels=[f"{v:.2f}" for v in values],padding=4,color="#193c36",fontsize=9)
ax.set_yticks(rows,names);ax.invert_yaxis();ax.set_xlim(0,max(r["seconds"][k] for r in runs for k in keys)*1.23)
ax.set_xlabel("Elapsed seconds");ax.grid(axis="x",alpha=.16);ax.set_axisbelow(True)
for spine in ax.spines.values():spine.set_visible(False)
ax.tick_params(axis="both",length=0);fig.text(.025,.94,"Recovery took longer than intake",size=18,weight="bold",color="#173530")
fig.text(.025,.889,"Two local filesystem runs  •  December 8, 2026",size=11,color="#49675d")
ax.legend(loc="lower right",frameon=False,fontsize=9)
fig.text(.025,.035,"¹ Includes the end-user drill, independent file comparisons and the changed-source coverage check.",size=9,color="#49675d")
fig.subplots_adjust(left=.22,right=.96,bottom=.17,top=.82);fig.savefig(project/"assets/stress-results.png",dpi=150);plt.close(fig)
