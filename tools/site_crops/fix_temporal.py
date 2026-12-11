"""Patch only raster temporal ranges in a .qgz: day 01 00:00:00 -> day 29 23:59:59 UTC,
month taken from each layer's datasource filename (site_XXX/YYYY_MM.tif).
Also project range -> 2020-07-01 .. 2026-09-29 UTC. Nothing else in the project changes."""
import re, sys, zipfile, shutil
qgz, out = sys.argv[1], sys.argv[2]
zin = zipfile.ZipFile(qgz)
name = [n for n in zin.namelist() if n.endswith(".qgs")][0]
xml = zin.read(name).decode("utf-8")
n_fixed = 0
def fix_layer(m):
    global n_fixed
    block = m.group(0)
    ds = re.search(r"<datasource>[^<]*site_\d{3}/(\d{4})_(\d{2})\.tif</datasource>", block)
    if not ds:
        return block
    y, mo = ds.groups()
    new, k = re.subn(r"(<fixedRange>\s*<start>)[^<]*(</start>\s*<end>)[^<]*(</end>)",
                     rf"\g<1>{y}-{mo}-01T00:00:00Z\g<2>{y}-{mo}-29T23:59:59Z\g<3>", block)
    n_fixed += k
    return new
xml = re.sub(r"<maplayer [^>]*>.*?</maplayer>", fix_layer, xml, flags=re.S)
xml, kp = re.subn(r"(<ProjectTimeSettings[^>]*>\s*<TemporalRange>\s*<start>)[^<]*(</start>\s*<end>)[^<]*(</end>)",
                  r"\g<1>2020-07-01T00:00:00Z\g<2>2026-09-29T23:59:59Z\g<3>", xml)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        zout.writestr(item, xml.encode("utf-8") if item.filename == name else zin.read(item.filename))
print(f"raster ranges fixed: {n_fixed}, project range fixed: {kp}")
