"""Add one extra month crop to an existing site, reusing the site's ORIGINAL stretch
(percentiles over the months from the initial export, phases pre/during/post in the
first run). Usage: add_crop.py POINT_ID YYYY_MM PHASE [ORIG_MONTHS_CSV]"""
import sys, math, numpy as np, pandas as pd, geopandas as gpd, rasterio
from rasterio.windows import Window
from pyproj import Transformer
PID, NEW, PHASE = int(sys.argv[1]), sys.argv[2], sys.argv[3]
REPO="/data/jaar_road_detection"; MOS=f"{REPO}/data/planet/mosaics"; OUT="/data/site_crops"
g=gpd.read_file(f"{REPO}/data/geopackages/roads_gw.gpkg",layer="construction_sites_visual",fid_as_index=True)
r=g.loc[PID]; x,y=r.geometry.x,r.geometry.y
lat=Transformer.from_crs(25832,4326,always_xy=True).transform(x,y)[1]
cx,cy=Transformer.from_crs(25832,3857,always_xy=True).transform(x,y)
s_=pd.Timestamp(r.start).strftime("%Y_%m"); e_=pd.Timestamp(r.end).strftime("%Y_%m")
import os; avail=sorted(m for m in os.listdir(MOS) if os.path.exists(f"{MOS}/{m}/mosaic.vrt"))
orig=[m for m in avail if m<s_][-3:]+[m for m in avail if s_<=m<=e_]+[m for m in avail if m>e_][:3]
assert NEW not in orig and not os.path.exists(f"{OUT}/site_{PID:03d}/{NEW}.tif"), "already exists"
def read(m):
    with rasterio.open(f"{MOS}/{m}/mosaic.vrt") as s:
        n=int(round(1000/math.cos(math.radians(lat))/s.res[0])); col,row=~s.transform*(cx,cy)
        w=Window(int(round(col-n/2)),int(round(row-n/2)),n,n)
        return s.read([6,4,2],window=w,boundless=True,fill_value=0), rasterio.windows.transform(w,s.transform), s.crs
olds=[read(m)[0] for m in orig]; A=np.stack(olds); valid=(A>0).all(axis=1)
lo=[np.percentile(A[:,b][valid],2) for b in range(3)]; hi=[np.percentile(A[:,b][valid],98) for b in range(3)]
def stretch(a):
    o=np.zeros(a.shape,np.uint8); ok=(a>0).all(axis=0)
    for b in range(3):
        sc=(a[b].astype(np.float32)-lo[b])/max(hi[b]-lo[b],1)*254+1
        o[b]=np.where(ok,np.clip(sc,1,255),0).astype(np.uint8)
    return o
with rasterio.open(f"{OUT}/site_{PID:03d}/{orig[-1]}.tif") as s: ex=s.read(); extr=s.transform
assert np.array_equal(stretch(olds[-1]),ex), "stretch does not reproduce existing crop"
a,tr,crs=read(NEW); assert tr==extr, "grid mismatch"
o=stretch(a)
fp=f"{OUT}/site_{PID:03d}/{NEW}.tif"
with rasterio.open(fp,"w",driver="GTiff",height=o.shape[1],width=o.shape[2],count=3,dtype="uint8",crs=crs,transform=tr,nodata=0,compress="DEFLATE",predictor=2,photometric="RGB") as d:
    d.write(o); d.colorinterp=[rasterio.enums.ColorInterp.red,rasterio.enums.ColorInterp.green,rasterio.enums.ColorInterp.blue]
i=pd.read_csv(f"{OUT}/index.csv")
i=pd.concat([i,pd.DataFrame([dict(point_id=PID,month=NEW,phase=PHASE,date=NEW.replace("_","-")+"-01",path=f"site_{PID:03d}/{NEW}.tif")])]).sort_values(["point_id","month"])
i.to_csv(f"{OUT}/index.csv",index=False)
print(f"ok: {fp}  valid={float((o[0]>0).mean()):.3f}  shape={o.shape}  index rows={len(i)}")
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
fig,ax=plt.subplots(1,2,figsize=(10,5.3))
for a_,(im,t) in zip(ax,[(stretch(olds[-1]),orig[-1]+" (último existente)"),(o,NEW+" (nuevo)")]): a_.imshow(im.transpose(1,2,0)); a_.set_title(t); a_.axis("off")
plt.tight_layout(); plt.savefig(f"{os.path.dirname(os.path.abspath(__file__))}/site{PID:03d}_{NEW}.png",dpi=80)
