"""Set a per-layer 2-98 % cumulative-cut stretch on the crop layers of given sites in the QGIS project.
usage: stretch_layers.py PROJECT.qgz SITE [SITE ...]   (QGIS must be closed)
Min/max per band are computed from each crop's valid (non-zero) pixels and stored in the project."""
import sys, zipfile, shutil, tempfile, os, numpy as np, rasterio, xml.etree.ElementTree as ET
qgz, sites = sys.argv[1], {int(s) for s in sys.argv[2:]}
base = os.path.dirname(os.path.abspath(qgz))
with zipfile.ZipFile(qgz) as z:
    members = {n: z.read(n) for n in z.namelist()}
qgs = [n for n in members if n.endswith(".qgs")][0]
raw = members[qgs].decode("utf-8")
root = ET.fromstring(raw)
n = 0
for ml in root.iter("maplayer"):
    if ml.get("type") != "raster": continue
    src = ml.findtext("datasource") or ""
    if not src.startswith("./site_"): continue
    if int(src[7:10]) not in sites: continue
    with rasterio.open(os.path.join(base, src[2:])) as s:
        a = s.read()
    ok = (a > 0).all(0)
    r = ml.find(".//rasterrenderer"); mmo = r.find("minMaxOrigin")
    mmo.find("limits").text = "CumulativeCut"
    for b, tag in enumerate(["red", "green", "blue"]):
        ce = r.find(f"{tag}ContrastEnhancement")
        lo, hi = (np.percentile(a[b][ok], [2, 98]) if ok.any() else (0, 255))
        ce.find("minValue").text = str(int(lo)); ce.find("maxValue").text = str(int(max(hi, lo + 1)))
        ce.find("algorithm").text = "StretchToMinimumMaximum"
    n += 1
# keep the original XML declaration / doctype header
head = raw[: raw.index("<qgis")]
members[qgs] = (head + ET.tostring(root, encoding="unicode")).encode("utf-8")
tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".qgz", dir=base).name
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
    for k, v in members.items(): z.writestr(k, v)
shutil.move(tmp, qgz)
print(f"stretched {n} layers for sites {sorted(sites)}")
