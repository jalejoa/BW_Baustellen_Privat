"""Render a site timeline (labelled months with crop) in the style of Figure 3.
usage: plot_ap2_site_timeline.py SITE OUT.png [ncols] [maxpanels] [highlight_from_YYYY_MM] [phase_text]
Reads /data/site_crops (crops + labels_merged.gpkg). Output style matches the interim report Figure 4 (site 5)."""
import sys, os, numpy as np, geopandas as gpd, rasterio, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
site=int(sys.argv[1]); out=sys.argv[2]; ncols=int(sys.argv[3]) if len(sys.argv)>3 else 4
maxp=int(sys.argv[4]) if len(sys.argv)>4 else 8; hl=sys.argv[5] if len(sys.argv)>5 else None
phase=sys.argv[6] if len(sys.argv)>6 else "main construction activity"
R="/data/site_crops"
lab=gpd.read_file(f"{R}/labels_merged.gpkg",layer="polygons_Karlsruhe").to_crs(3857)
lab=lab[lab.point_id==site]; lab["ym"]=lab.month.astype(str).str[:7].str.replace("-","_")
months=[m for m in sorted(lab.ym.unique()) if os.path.exists(f"{R}/site_{site:03d}/{m}.tif")]
if len(months)>maxp: months=[months[i] for i in np.linspace(0,len(months)-1,maxp).round().astype(int)]
imgs=[]
for m in months:
    with rasterio.open(f"{R}/site_{site:03d}/{m}.tif") as s: imgs.append((s.read([1,2,3]).transpose(1,2,0).astype(float),s.bounds))
allpx=np.concatenate([i[0].reshape(-1,3) for i in imgs]); lo,hi=np.percentile(allpx,[2,98],axis=0)
nrows=int(np.ceil(len(months)/ncols))
fig,axs=plt.subplots(nrows,ncols,figsize=(ncols*2.5,nrows*2.75+0.4),dpi=240,squeeze=False)
for ax in axs.flat: ax.axis("off")
for ax,m,(im,b) in zip(axs.flat,months,imgs):
    ax.axis("on"); ax.set_xticks([]); ax.set_yticks([])
    ax.imshow(np.clip((im-lo)/(hi-lo),0,1),extent=(b.left,b.right,b.bottom,b.top))
    lab[lab.ym==m].boundary.plot(ax=ax,color="#FFD000",lw=1.1)
    ax.set_xlim(b.left,b.right); ax.set_ylim(b.bottom,b.top)
    red=hl and m>=hl; t=m.replace("_","-")
    ax.set_title(t,fontsize=9,color="#B5001F" if red else "k",fontweight="bold" if red else "normal")
    for sp in ax.spines.values(): sp.set_color("#B5001F" if red else "k"); sp.set_linewidth(2.5 if red else 0.6)
sup=(f"Site {site}: labelled months with an RGB crop (Planet R6/G4/B2, per-site 2–98 % stretch, ~1×1 km);\n"
     "yellow = construction polygon" + (f"; {hl.replace('_','-')} onwards (red frame) = {phase}" if hl else ""))
fig.suptitle(sup,fontsize=9); plt.tight_layout(); plt.savefig(out,bbox_inches="tight"); print(out, months)
