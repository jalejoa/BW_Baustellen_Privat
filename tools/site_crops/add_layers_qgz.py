"""Add existing crop .tif files as temporal layers to the QGIS project (generalised patch_qgz3.py).
usage: /usr/bin/python3 add_layers_qgz.py SITE PHASE YYYY_MM [YYYY_MM ...]   (QGIS must be closed)
Temporal range per layer: day 01 00:01:00Z -> day 29 23:59:59Z (project convention)."""
import os, sys; os.environ["QT_QPA_PLATFORM"] = "offscreen"
from qgis.core import QgsApplication, QgsProject, QgsRasterLayer, Qgis, QgsDateTimeRange
from qgis.PyQt.QtCore import QDateTime, QDate, QTime, Qt
site, phase, months = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
app = QgsApplication([], False); app.initQgis()
p = QgsProject.instance(); assert p.read("/data/site_crops/site_crops.qgz")
g = p.layerTreeRoot().findGroup("crops").findGroup(f"site_{site:03d}"); assert g
have = {c.name().split()[1] for c in g.children()}
for month in months:
    if month in have: print("ya estaba", month); continue
    rl = QgsRasterLayer(f"/data/site_crops/site_{site:03d}/{month}.tif", f"{site:03d} {month} {phase}"); assert rl.isValid()
    y, m = map(int, month.split("_")); tp = rl.temporalProperties(); tp.setIsActive(True)
    tp.setMode(Qgis.RasterTemporalMode.FixedTemporalRange)
    tp.setFixedTemporalRange(QgsDateTimeRange(QDateTime(QDate(y, m, 1), QTime(0, 1, 0), Qt.UTC),
                                              QDateTime(QDate(y, m, 29), QTime(23, 59, 59), Qt.UTC)))
    p.addMapLayer(rl, False)
    pos = sum(1 for c in g.children() if c.name().split()[1] < month); g.insertLayer(pos, rl)
print(f"site_{site:03d}:", [c.name().split()[1] for c in g.children()])
assert p.write(); app.exitQgis()
