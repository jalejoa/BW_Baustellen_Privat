import os, sys, calendar
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import csv, itertools
from qgis.core import (QgsApplication, QgsProject, QgsRasterLayer, QgsVectorLayer, Qgis,
                       QgsDateTimeRange, QgsCoordinateReferenceSystem, QgsRectangle)
from qgis.PyQt.QtCore import QDateTime, QDate, QTime
OUT = sys.argv[1]
app = QgsApplication([], False); app.initQgis()
p = QgsProject.instance(); p.setFileName(f"{OUT}/site_crops.qgz")
p.writeEntryBool("Paths", "/Absolute", False)
p.setCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
root = p.layerTreeRoot()
for uri, name in [(f"{OUT}/labels.gpkg|layername=polygons_Karlsruhe", "polygons_Karlsruhe"),
                  (f"{OUT}/sites.gpkg|layername=sites", "sites"),
                  (f"{OUT}/sites.gpkg|layername=footprints", "footprints")]:
    v = QgsVectorLayer(uri, name, "ogr"); assert v.isValid(), uri
    if name == "footprints":
        v.renderer().symbol().symbolLayer(0).setFillColor(v.renderer().symbol().color().fromRgb(0,0,0,0))
        v.renderer().symbol().symbolLayer(0).setStrokeColor(v.renderer().symbol().color().fromRgb(255,0,0))
    p.addMapLayer(v)
rows = list(csv.DictReader(open(f"{OUT}/index.csv")))
gall = root.addGroup("crops")
for pid, sub in itertools.groupby(rows, key=lambda r: int(r["point_id"])):
    g = gall.addGroup(f"site_{pid:03d}"); g.setExpanded(False)
    for r in sub:
        rl = QgsRasterLayer(f"{OUT}/{r["path"]}", f"{pid:03d} {r["month"]} {r["phase"]}")
        assert rl.isValid(), r["path"]
        y, m = map(int, r["month"].split("_"))
        tp = rl.temporalProperties(); tp.setIsActive(True)
        tp.setMode(Qgis.RasterTemporalMode.FixedTemporalRange)
        tp.setFixedTemporalRange(QgsDateTimeRange(
            QDateTime(QDate(y, m, 1), QTime(0, 0)),
            QDateTime(QDate(y, m, calendar.monthrange(y, m)[1]), QTime(23, 59, 59))))
        p.addMapLayer(rl, False); g.addLayer(rl)
gall.setExpanded(False)
tc = p.timeSettings()
tc.setTemporalRange(QgsDateTimeRange(QDateTime(QDate(2020,7,1),QTime(0,0)), QDateTime(QDate(2026,9,30),QTime(23,59,59))))
tc.setTimeStep(1); tc.setTimeStepUnit(Qgis.TemporalUnit.Months)
assert p.write(), "write failed"
print("layers:", len(p.mapLayers()))
app.exitQgis()
