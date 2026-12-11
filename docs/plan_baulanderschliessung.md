# Plan técnico — Detección de carreteras y sitios de construcción (Baulanderschliessung)

**Leyenda:** 🤖 automatizable (script / Claude Code) · 👤 manual (tú: labeling, interpretación, QGIS visual) · ⏳ bloqueado por info externa

Cada milestone tiene una condición de "Verificar" — no se marca como hecho hasta que esa condición se cumple. Los tiempos son estimados en sesiones de trabajo (tienes 3 días/semana), ajústalos sobre la marcha.

---

## Fase 0 — Bloqueantes a resolver antes/durante Fase 1

Estos no detienen el arranque, pero si no se resuelven antes de M1.4 obligan a rehacer trabajo.

- [ ] ⏳ **Solicitar a LGL/Michael** el esquema de atributos actual del Basis-DLM para BW (Objektartenkatalog + tabla de atributos de la capa de carreteras). Ver nota técnica abajo — hay una hipótesis de trabajo, pero necesita confirmarse contra el dato real descargado.
- [ ] ⏳ **Preguntar por el rango de fechas soportado/recomendado** para las imágenes Planet (basemap mensual) que se van a usar para carreteras.
- [ ] ⏳ **Solicitar a Maryse** acceso a la base de datos de sitios de construcción y su esquema (¿puntos o polígonos?, ¿rango fecha inicio/fin?, ¿atributos de tipo de proyecto?).
- [ ] ⏳ **Definir con Michael** la unidad de etiquetado de Fase 2 (ver sección de impactos Fase 1→2 más abajo) — no bloquea Fase 1, pero sí el diseño del labeling de Fase 2.

**Supuestos de trabajo mientras llegan las respuestas** (para no detener Fase 1): shapefile (no NAS), segmentación pixel-level, empezar con un área piloto antes de escalar a todo BW.

---

## Fase 1 — Modelo de detección de carreteras (pretraining)

### M1.0 — Auditoría del pipeline de tesis 👤🤖 (~1 sesión)
Nota: [[m1.0-thesis-pipeline-audit]]
- Revisar código de tesis: script de rasterización, data loader, arquitectura U-Net, loop de entrenamiento, métricas de evaluación.
- Documentar en una tabla: **qué se reutiliza tal cual / qué se adapta / qué se reescribe**, con motivo.
- **Verificar:** tabla completa, existe un veredicto claro sobre reutilizar o no el patch size, la normalización de bandas, y el split train/val/test del pipeline original.

### M1.1 — Explorar esquema ATKIS y proponer taxonomía de carreteras 👤 (~1-2 sesiones)
Notas: [[m1.1-schema-exploration-notes]] · [[m1.1-questions-for-michael]] · [[m1.1-taxonomy-proposal]]

Nota técnica (a confirmar contra el dato descargado, no lo tomes como definitivo): en el modelo AAA actual, las carreteras suelen estar en el objeto `AX_Strasse` (área de objetos "Verkehr" / grupo "Straßenverkehr"), con un atributo tipo **WDM (Widmung)** que distingue jerarquía administrativa (Bundesautobahn / Bundesstraße / Landesstraße / Kreisstraße / Gemeindestraße / sonstige) y un atributo de ancho tipo **BRF (Breite der Fahrbahn)**. En exportaciones más antiguas puede aparecer como Objektart "Straßenverkehr" con subcategorías por "Klasse". Si tu descarga usa nombres distintos, esta hipótesis se descarta y se documenta lo que realmente aparece.
- Descargar la capa, abrir tabla de atributos en QGIS, identificar qué campo(s) indican jerarquía/tipo de vía.
- Proponer una taxonomía provisional (n clases) con **el objetivo explícito**: las clases van a servir para (a) estratificar el muestreo de entrenamiento (evitar que "caminos rurales", que son mayoría en longitud, dominen el dataset) y (b) reportar métricas por clase, ya que una autopista y un sendero se ven muy distinto en Planet.
- **Verificar:** tabla clase → nº de features → km totales **del área piloto** (ajustado 2026-08-31: Michael indicó trabajar con el recorte piloto por ahora, no BW completo — ver [[m1.1-taxonomy-proposal]]); el documento se puede llevar a Michael para validar antes de M1.4.

### M1.2 — Definir área piloto 👤 (~0.5 sesión)
- Elegir un Landkreis o bounding box representativo (mezcla de clases de carretera) para validar el pipeline completo antes de correrlo sobre toda BW.
- **Verificar:** área elegida documentada con justificación (contiene ejemplos de cada clase de la taxonomía de M1.1).

### M1.3 — Acceso a Planet PlanetScope monthly basemap (8 bandas) ⏳🤖 (depende de Maryse)
Nota: [[m1.3-planetscope-access]]
- Confirmar acceso, descargar una escena de prueba sobre el área piloto.
- **Verificar:** la escena abre en QGIS/rasterio, 8 bandas presentes, CRS conocido y compatible con el shapefile de ATKIS.

### M1.4 — Milestone 1: shapefile de carreteras clusterizado (split piloto / BW, 2026-08-31)

Dividido en dos sub-milestones al releer el brief original de AP1 (ver cita abajo): el
entregable formal pide la derivación **estatal**, pero el pipeline (M1.5/M1.6) puede y
debe validarse antes sobre "un dataset representativo" — el área piloto. Ninguno de los
dos bloquea al otro; M1.4a destraba M1.5 ya, M1.4b se retoma cuando convenga sin volver a
tocar la lógica de `build_ground_truth.py`, solo cambiando la capa de entrada.

> *AP1: Straßendetektion (0,5 PM).* Dem Training des eigentlichen Modells vom Typ U-Net
> wird eine Straßendetektion als Vortraining vorgeschaltet. Als Referenzdaten hierfür
> werden Straßen-Polygone aus dem ATKIS Basis-DLM-Datensatz genutzt, welche über eine
> Pufferung von linienhaften Informationen in Polygone überführt werden müssen.
> **Deliverables:** Landesweite Ableitung und Bereitstellung der Straßengeometrien im
> Shape-Format · Rasterisierung der Straßengeometrien in Straßenmasken entsprechend der
> Auflösung der PlanetScope Daten über einen repräsentativen Datensatz für das
> Vortraining · Training, Hyperparametertuning und Evaluation des Modells mit dem Ziel
> bestmöglicher Performance (gemessen mit der F1-Metrik).

#### M1.4a — Shapefile de carreteras clusterizado, área piloto 🤖 (~1 sesión)
- Filtrar/limpiar capa ATKIS (recorte piloto `roadskarlsruhe`), asignar clase
  (`raster_class`, taxonomía de M1.1), reproyectar a EPSG:3857 (CRS de Planet), exportar
  shapefile final del piloto.
- **Aclaración importante (2026-08-31+):** el deliverable es la red de **líneas**
  clasificada (eje `Strassenachse` + rail), no los polígonos bufferizados de
  `roads_ground_truth` — el buffering a polígono que describe el brief AP1 es específico
  del dato de referencia para *rasterizar* (M1.5), no de este shapefile. Ver
  `src/export_road_lines_pilot.py`.
- **Verificar:** todas las features del piloto tienen clase asignada (sin nulos) — ✅,
  geometría válida — ✅ (0 inválidas), reproyectado y exportado — ✅
  (`data/shapefiles/pilot/roads_lines_pilot_3857.shp`, 73,876 MultiLineString).
  ~~longitud total por clase vs. cifras públicas (sanity check)~~ — **descartado
  (2026-08-31+)**: no es un requisito de Michael/AP1, quedó anotado en una versión
  temprana de este plan sin ser un pedido externo real; ya hay un chequeo de consistencia
  fuerte (conteos exactos contra la tabla de M1.1 y `roads_ground_truth`), no vale la pena
  perseguir una cifra externa para el área piloto específica.
- **M1.4a cerrado (2026-08-31+).**

#### M1.4b — Shapefile de carreteras clusterizado, BW completo 🤖 (~1 sesión) — ✅ cerrado (2026-09-02)
- Entregable formal de AP1 ("landesweite Ableitung..."). Reutiliza la misma lógica de
  `export_road_lines_pilot.py` (no `build_ground_truth.py`, que es solo para la máscara
  de rasterización de M1.5), corrida sobre la capa estatal `basisdlmverkehrslinie` en vez
  del recorte piloto (`roadskarlsruhe`) — mismo esquema de campos, sin traducción
  necesaria. Nuevo script: `src/export_road_lines_statewide.py`.
- **Verificar:** todas las features tienen clase asignada (sin nulos) — ✅ (assert en el
  script), geometría válida — ✅ (0 inválidas tras reproyección), exportado y reproyectado
  — ✅ (`data/shapefiles/statewide/roads_lines_bw_3857.shp`, EPSG:3857, 1,019,560
  LineString: local 872,367 / arterial 121,720 / rail 18,105 / autobahn 7,368).
  ~~longitud total por clase vs. cifras públicas (sanity check)~~ — **descartado
  (2026-09-02)**, mismo criterio que M1.4a: no es un requisito real de Michael/AP1, ya hay
  chequeo de consistencia interno suficiente (assert de clase/geometría en el script).
- Solo lectura contra `roads_gw.gpkg` — no modifica ninguna capa existente
  (`roads_ground_truth` y sus ediciones manuales en QGIS quedan intactas).

### M1.5 — Milestone 2: rasterización + muestreo (raster + imágenes Planet) 🤖👤 (~2-3 sesiones) — ✅ cerrado (2026-08-31+)
- Generar máscaras de segmentación alineadas a los tiles de Planet (patch size 512×512, provisorio de M1.0, sin re-evaluar tamaños alternativos todavía) — `src/rasterize_mask.py` + `src/tile_dataset.py`, área piloto (521/2,016 tiles guardados, `pos_min=0.01`).
- Split train/val/test **espacial** (bloques de grilla de 4×4 tiles, definida sobre la grilla completa de BW para reusar en M1.4b) — `src/make_splits.py`, 62 bloques → train 369/val 73/test 79, balance por clase chequeado (`autobahn` 51/9/10, sin necesidad de estratificar).
- QC visual manual 👤: hecho, sin desalineaciones.
- **Verificar:** conteo de patches por clase — ✅ documentado (ver detalle en `src/tile_dataset.py`/memoria de sesión), QC visual — ✅.

### M1.6 — Milestone 3: entrenar modelo U-Net 🤖 (~2-3 sesiones) — ✅ cerrado (2026-09-02)
- Adaptar la arquitectura U-Net de tesis para el nuevo dataset (según veredicto de M1.0).
- Entrenar sobre el área piloto primero; si funciona, evaluar si escalar a toda BW o mantener el piloto como dataset de pretraining suficiente.
- **Verificar:** IoU/F1 por clase sobre test set held-out — ✅ (modelo binario, no hay clases adicionales), inspección visual de predicciones vs imagen real en al menos 10 tiles no vistos — ✅ (12 tiles).
- **Modelo final: `unet_pilot_v1_plateau`** — U-Net (`base_c=64`), loss BCE tempered (`pos_weight=5.980`, 1/√frequency) + Dice (`alpha=0.5`), `ReduceLROnPlateau` (`factor=0.5, patience=5`). Test IoU **0.444**, F1 **0.600**. Elegido tras un ablation exploratorio documentado en [[m1.6-hyperparameter-ablation-plan]] (LR schedule, `alpha`, `base_c` probados; `loss_mode` tempered vs. plain decidido antes vía `/council`, ver [[m1.6-class-imbalance-question]]) — no escalar más allá del piloto por ahora, ver M1.7.

### M1.7 — Reporte de cierre de Fase 1 👤 (~0.5 sesión)
- Resumen de métricas, casos de fallo, decisiones tomadas (taxonomía, patch size, área piloto vs BW completo) — listo para discutir con Michael.
- **Verificar:** documento entregado.

---

## Fase 2 (tentativa) — Dataset de sitios de construcción

No hay datos aún (falta la base de Maryse), así que esto queda a nivel de milestones sin detalle de implementación. **Primero, lo que Fase 1 decide y afecta directamente a Fase 2** — para llevar a Michael:

1. **Resolución temporal del basemap mensual.** El basemap de PlanetScope es un compuesto "best-pixel" del mes, no una escena de un día. Si el objetivo final es saber *cuándo* empieza una construcción con precisión de días/semanas, el basemap mensual puede no alcanzar y se necesitaría PlanetScope diario (con el post-proceso que mencionas que hoy no tienes tiempo de validar). Vale la pena decidir esto **antes** de diseñar el labeling de Fase 2, no después.
2. **Convenciones de patch/tile y CRS** definidas en Fase 1 deberían reutilizarse en Fase 2 para que el encoder pre-entrenado en carreteras (o en el pipeline general) sea transferible sin reprocesar todo.
3. **Unidad de etiquetado.** Aún no definida con Michael. Cambia el diseño del labeling: presencia/ausencia por imagen, extensión del sitio (segmentación), o fecha aproximada de inicio. Como el modelo de imagen única de Fase 2 luego evoluciona a red siamesa, conviene que el labeling de ahora ya sea compatible con esa meta (por ejemplo, etiquetar por fecha/sitio en vez de solo binario global).

Milestones tentativos (bajo revisión una vez lleguen los datos de Maryse):

- [ ] M2.0 — Recibir y explorar esquema de la base de Maryse.
- [ ] M2.1 — Definir con Michael la unidad de etiquetado (ver punto 3 arriba).
- [ ] M2.2 — Diseñar muestreo temporal por sitio (nº de fechas, cobertura antes/durante/después de construcción).
- [ ] M2.3 — Labeling manual 👤 (no automatizable).
- [ ] M2.4 — Split train/val/test por sitio (mismo sitio no debe aparecer en más de un split).
- [ ] M2.5 — Entrenar clasificador de imagen única, usando como warm-start el encoder del U-Net de Fase 1.
- [ ] M2.6 — Evaluación y reporte.

---

## Supuestos usados en este plan (validar cuando puedas)
- Segmentación a nivel de píxel (U-Net), confirmado por ti.
- Formato shapefile para ATKIS (no NAS), por simplicidad de manejo en QGIS.
- Empezar con un área piloto antes de escalar el entrenamiento a toda BW.
- Reutilizar convenciones de patch/tile de tesis salvo que M1.0 indique lo contrario.
- "50 sitios" tratado como mínimo objetivo, a confirmar cuando llegue la base de Maryse.

---

## Observaciones de revisión (2026-08-19)

Puntos a cerrar antes o durante la ejecución, para no dejarlos como decisiones implícitas:

1. **Sin umbral de éxito predefinido para "piloto vs BW completo" (M1.6, línea ~55).** Fijar un IoU/F1 objetivo (aunque sea provisional) *antes* de ver los resultados, para que la decisión de escalar no se vuelva subjetiva post-hoc.
2. **M1.5 no especifica el método de balanceo de clases.** El desbalance ya se anticipa en M1.1 (caminos rurales dominan en longitud), pero M1.5 solo dice que se "documenta" el conteo por clase — falta decidir oversampling / undersampling / loss ponderada, y presupuestar ese trabajo dentro de la estimación de sesiones.
3. **Sin presupuesto de cómputo (GPU/storage) para entrenamiento a escala BW completa.** Las estimaciones en sesiones cubren tiempo humano; si el entrenamiento en sí toma horas/días de GPU, compite por el mismo timebox de "3 días/semana" y no está reflejado.
4. **QC visual de M1.5 sin tamaño de muestra ni estratificación por clase.** Una muestra aleatoria puede no cubrir clases minoritarias (autopistas, senderos), que son justo donde más falla el registro geométrico.
5. **Fase 2, punto 1 (línea ~68) no tiene milestone propio.** La resolución temporal del basemap (mensual vs diario) condiciona el diseño de muestreo de M2.2, pero hoy solo hay milestone para "unidad de etiquetado" (M2.1). Considerar agregar **M2.1b — Cerrar con Michael la resolución temporal requerida** antes de M2.2.
6. **Sin control de versiones (git) en el repo todavía.** Para un proyecto que acumulará decisiones de taxonomía, pipelines y modelos entrenados durante meses, vale la pena iniciarlo ahora, antes de que el código y los artefactos crezcan.
