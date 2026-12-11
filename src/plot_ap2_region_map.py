"""Region Mittlerer Oberrhein: Planet 2025-07 RGB backdrop + AP2 site inventory (EPSG:25832).
usage: plot_ap2_region_map.py OUT.png
Inputs: data/geopackages/roads_gw.gpkg, /data/site_crops/sites.gpkg, data/geopackages/labels.gpkg, Planet 2025_07 VRT."""
import sys, numpy as np, geopandas as gpd, rasterio, matplotlib
from rasterio.warp import reproject, Resampling
from rasterio.transform import from_origin
from rasterio.features import geometry_mask
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
out=sys.argv[1]; P="/data/jaar_road_detection/data/geopackages/roads_gw.gpkg"
reg=gpd.read_file(P,layer="regionkarlsruhe").to_crs(25832)
bw=gpd.read_file(P,layer="basisdlm_bundesland").to_crs(25832)
roads=gpd.read_file(P,layer="roadskarlsruhe",where="klasse IN ('Bundesautobahn','Bundesstraße')").to_crs(25832)
sites=gpd.read_file("/data/site_crops/sites.gpkg",layer="sites").to_crs(25832)
th=gpd.read_file("/data/jaar_road_detection/data/geopackages/labels.gpkg",layer="labels_masterthesis").to_crs(25832)
th=th[th.intersects(reg.union_all())&~th["order"].isin([52,265])]
thc=th.dissolve("order").representative_point()
# Planet backdrop at 50 m
res=50; x0,y0,x1,y1=reg.total_bounds; x0-=2000;y0-=2000;x1+=2000;y1+=2000
W,H=int((x1-x0)/res),int((y1-y0)/res); tr=from_origin(x0,y1,res,res); rgb=np.zeros((3,H,W),np.float32)
with rasterio.open("/data/jaar_road_detection/data/planet/mosaics/2025_07/mosaic.vrt") as s:
    for i,b in enumerate([6,4,2]):
        reproject(rasterio.band(s,b),rgb[i],dst_transform=tr,dst_crs="EPSG:25832",resampling=Resampling.average,src_nodata=0,dst_nodata=0)
inside=~geometry_mask(reg.geometry,(H,W),tr)
v=rgb[:,inside]; lo,hi=np.percentile(v[:,v.min(0)>0],[2,98],axis=1)
img=np.clip((rgb.transpose(1,2,0)-lo)/(hi-lo),0,1)**0.9
img=np.where(inside[...,None],img,0.95)  # light grey outside the region
fig,ax=plt.subplots(figsize=(7.5,8.6),dpi=240)
ax.imshow(img,extent=(x0,x1,y0,y1))
roads.plot(ax=ax,color="white",lw=0.35,alpha=0.55)
reg.boundary.plot(ax=ax,color="k",lw=1.2)
act=sites[sites.status!="discarded"]; dis=sites[sites.status=="discarded"]
ax.scatter(thc.x,thc.y,s=34,marker="s",c="#36C5F0",ec="k",lw=0.6,zorder=5)
ax.scatter(act.geometry.x,act.geometry.y,s=38,c="#FFD000",ec="k",lw=0.6,zorder=6)
ax.scatter(dis.geometry.x,dis.geometry.y,s=30,marker="x",c="#E0002A",lw=1.4,zorder=6)
for sid in (5,19,33):
    p=sites[sites.point_id==sid].geometry.iloc[0]
    ax.annotate(str(sid),(p.x,p.y),xytext=(5,5),textcoords="offset points",fontsize=8,fontweight="bold",
                color="k",bbox=dict(boxstyle="round,pad=0.15",fc="white",ec="none",alpha=0.85),zorder=7)
ax.set_xlim(x0,x1); ax.set_ylim(y0,y1); ax.set_xticks([]); ax.set_yticks([])
# scale bar 10 km
sx,sy=x0+3000,y0+3000; ax.plot([sx,sx+10000],[sy,sy],color="k",lw=4,solid_capstyle="butt"); ax.plot([sx,sx+10000],[sy,sy],color="white",lw=2,solid_capstyle="butt")
ax.plot([sx,sx+5000],[sy,sy],color="k",lw=2,solid_capstyle="butt")
ax.text(sx+5000,sy+1100,"10 km",ha="center",fontsize=8,bbox=dict(fc="white",ec="none",alpha=0.8,pad=1))
ax.annotate("N",xy=(x1-3500,y1-3000),xytext=(x1-3500,y1-7500),ha="center",fontsize=10,fontweight="bold",
            arrowprops=dict(arrowstyle="-|>",color="k",lw=1.5),bbox=dict(fc="white",ec="none",alpha=0.8,pad=1))
H_=[Line2D([],[],ls="",marker="o",mfc="#FFD000",mec="k",ms=7,label=f"AP2 site inventory (n = {len(act)})"),
    Line2D([],[],ls="",marker="s",mfc="#36C5F0",mec="k",ms=6,label=f"Master's thesis sites used (n = {len(thc)})"),
    Line2D([],[],ls="",marker="x",color="#E0002A",mew=1.6,ms=7,label=f"Discarded (n = {len(dis)})"),
    Line2D([],[],color="k",lw=1.2,label="Region Mittlerer Oberrhein (pilot)"),
    Line2D([],[],color="#888",lw=1,label="Motorways and federal roads")]
ax.legend(handles=H_,loc="lower right",fontsize=7.5,framealpha=0.9)
# inset BW
ia=ax.inset_axes([0.0,0.78,0.24,0.22]); bw.plot(ax=ia,fc="#eee",ec="#555",lw=0.5); reg.plot(ax=ia,fc="#E0002A",ec="none")
ia.set_xticks([]); ia.set_yticks([]); ia.set_title("Baden-Württemberg",fontsize=6.5,pad=2); ia.set_facecolor("white")
for sp in ia.spines.values(): sp.set_color("#555")
plt.savefig(out,bbox_inches="tight"); print(out,len(act),len(thc),len(dis))
