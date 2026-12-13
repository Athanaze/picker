"""Compare two thermal boundaries at the same electrical load and ambient."""
from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib as mpl
import numpy as np


def draw(fields, cases):
    for which in ("open","restricted"):
        compare(fields, cases, which)


def compare(fields, cases, which):
    prefix = "" if which == "open" else "restricted_"
    ink = "#112e44"
    mpl.rcParams.update({"font.family":"DejaVu Sans", "text.color":ink})
    fig = plt.figure(figsize=(12,7.65), facecolor="#f7fafb")
    fig.text(.046,.939,f"Rev C   /   {which.capitalize()} cooling",size=21,weight="bold")
    fig.text(.046,.891,"Front PCB surface  •  40 °C ambient  •  1.50 A per servo  •  two 0.5 A accessories  •  50 mΩ jack loop",
             size=12, color="#425f72")
    for col,(key,label) in enumerate([(prefix+"target","PCB alone"),(prefix+"plate","With insulated plate")]):
        data, field = cases[key], fields[key]
        left = .046 + .446*col
        ax = fig.add_axes([left,.188,.420,.606])
        im = ax.imshow(field,cmap="inferno",vmin=40,vmax=130,extent=(0,98,96,0),interpolation="nearest")
        ax.set_axis_off()
        ax.set_title(label,loc="left",fontsize=14,weight="bold",pad=10)
        ax.set_title(f"h = {data['h_W_m2K']} W/m²K",loc="right",fontsize=11,pad=10)
        for name,x,y,tx,ty in [("J2",52,9,36,8),("Q1",53,25,37,29),
                              ("U3",74,24,86,15),("U4",74,58,86,69),("U2",22,78,12,68)]:
            y,ty = y+6,ty+6
            ax.scatter([x],[y],s=24,edgecolor="white",facecolor=ink,lw=1,zorder=3)
            ax.annotate(name,(x,y),xytext=(tx,ty),va="center",ha="center",color="white",
                        weight="bold",fontsize=10,bbox=dict(boxstyle="round,pad=0.27",fc=ink,ec="none"),
                        arrowprops=dict(arrowstyle="-",lw=1.1,color="white",shrinkB=3))
        peak = max(data["junction_proxy_C"].values())
        fig.text(left,.138,f"Surface peak  {np.nanmax(field):.0f} °C",size=11.2,weight="bold")
        fig.text(left+.199,.138,f"Peak junction estimate  {peak:.0f} °C",size=11.2,weight="bold",
                 color="#ad3820" if peak>=125 else ink)
    cax = fig.add_axes([.935,.188,.013,.606])
    cb = fig.colorbar(im,cax=cax,ticks=[40,55,70,85,100,115,130])
    cb.ax.set_title("°C",pad=10,fontsize=11)
    cb.outline.set_visible(False)
    cb.ax.tick_params(colors=ink,length=0,pad=5)
    fig.text(.046,.065,"Steady-state model  /  The maps show board temperatures. TI recommends a maximum junction temperature of 125 °C.",
             fontsize=10.5,color="#425f72")
    fig.savefig(Path(__file__).with_name("heat.png" if which=="open" else "restricted.png"),dpi=165)
    plt.close(fig)
