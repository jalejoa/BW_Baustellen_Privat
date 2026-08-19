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
- Revisar código de tesis: script de rasterización, data loader, arquitectura U-Net, loop de entrenamiento, métricas de evaluación.
- Documentar en una tabla: **qué se reutiliza tal cual / qué se adapta / qué se reescribe**, con motivo.
- **Verificar:** tabla completa, existe un veredicto claro sobre reutilizar o no el patch size, la normalización de bandas, y el split train/val/test del pipeline original.

### M1.1 — Explorar esquema ATKIS y proponer taxonomía de carreteras 👤 (~1-2 sesiones)
Nota técnica (a confirmar contra el dato descargado, no lo tomes como definitivo): en el modelo AAA actual, las carreteras suelen estar en el objeto `AX_Strasse` (área de objetos "Verkehr" / grupo "Straßenverkehr"), con un atributo tipo **WDM (Widmung)** que distingue jerarquía administrativa (Bundesautobahn / Bundesstraße / Landesstraße / Kreisstraße / Gemeindestraße / sonstige) y un atributo de ancho tipo **BRF (Breite der Fahrbahn)**. En exportaciones más antiguas puede aparecer como Objektart "Straßenverkehr" con subcategorías por "Klasse". Si tu descarga usa nombres distintos, esta hipótesis se descarta y se documenta lo que realmente aparece.
- Descargar la capa, abrir tabla de atributos en QGIS, identificar qué campo(s) indican jerarquía/tipo de vía.
- Proponer una taxonomía provisional (n clases) con **el objetivo explícito**: las clases van a servir para (a) estratificar el muestreo de entrenamiento (evitar que "caminos rurales", que son mayoría en longitud, dominen el dataset) y (b) reportar métricas por clase, ya que una autopista y un sendero se ven muy distinto en Planet.
- **Verificar:** tabla clase → nº de features → km totales en BW; el documento se puede llevar a Michael para validar antes de M1.4.

### M1.2 — Definir área piloto 👤 (~0.5 sesión)
- Elegir un Landkreis o bounding box representativo (mezcla de clases de carretera) para validar el pipeline completo antes de correrlo sobre toda BW.
- **Verificar:** área elegida documentada con justificación (contiene ejemplos de cada clase de la taxonomía de M1.1).

### M1.3 — Acceso a Planet PlanetScope monthly basemap (8 bandas) ⏳🤖 (depende de Maryse)
- Confirmar acceso, descargar una escena de prueba sobre el área piloto.
- **Verificar:** la escena abre en QGIS/rasterio, 8 bandas presentes, CRS conocido y compatible con el shapefile de ATKIS.

### M1.4 — Milestone 1: shapefile de carreteras clusterizado para toda BW 🤖 (~1-2 sesiones)
- Filtrar/limpiar capa ATKIS, asignar clase (según taxonomía de M1.1), reproyectar al CRS de Planet, exportar shapefile final.
- **Verificar:** todas las features tienen clase asignada (sin nulos), geometría válida, longitud total por clase razonable vs cifras públicas de red vial de BW (sanity check).

### M1.5 — Milestone 2: rasterización + muestreo (raster + imágenes Planet) 🤖👤 (~2-3 sesiones)
- Generar máscaras de segmentación alineadas a los tiles de Planet (definir patch size — reusar el de tesis si M1.0 lo confirma, si no justificar el nuevo).
- Split train/val/test **espacial** (por tile/región, no aleatorio a nivel de píxel) para evitar data leakage.
- QC visual manual 👤: overlay máscara vs imagen Planet para una muestra aleatoria de patches en QGIS.
- **Verificar:** conteo de patches por clase (balance/desbalance documentado), QC visual sin desalineaciones geométricas evidentes.

### M1.6 — Milestone 3: entrenar modelo U-Net 🤖 (~2-3 sesiones)
- Adaptar la arquitectura U-Net de tesis para el nuevo dataset (según veredicto de M1.0).
- Entrenar sobre el área piloto primero; si funciona, evaluar si escalar a toda BW o mantener el piloto como dataset de pretraining suficiente.
- **Verificar:** IoU/F1 por clase sobre test set held-out, inspección visual de predicciones vs imagen real en al menos 10 tiles no vistos.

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
