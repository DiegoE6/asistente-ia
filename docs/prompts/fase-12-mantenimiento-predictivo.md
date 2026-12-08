# Fase 12 — Mantenimiento predictivo (ML clásico)

Lee antes: `CLAUDE.md`, `docs/00-plan-general.md` y las notas de las fases 1, 4, 7 y 9.

**Primero preséntame el plan y espera mi "adelante"** (ver "Flujo de trabajo" en CLAUDE.md).

## Objetivo

Que el copiloto pueda responder **"¿qué equipo tiene más riesgo de fallar en las próximas dos
semanas y por qué?"** con un modelo de Machine Learning clásico (Pandas + Scikit-learn), medido
con honestidad, y que el agente lo use como una herramienta más (`riesgo_de_falla`) con su fuente.

Lo que más importa en esta fase no es un número alto, sino **hacerlo bien**: sin fuga de datos,
con una línea base contra la cual comparar, con métricas adecuadas para clases desbalanceadas y
diciendo claramente qué se probó y qué no.

## 1. Datos de sensores simulados

- Nueva tabla en la planta de ejemplo (`data/ejemplo/planta.sqlite`), generada por script con
  semilla fija (reproducible), por ejemplo `lecturas_sensores`: una lectura **diaria agregada**
  por equipo (fecha, horas de operación, vibración, temperatura y corriente, o lo que tenga
  sentido según el tipo de equipo; propón columnas y unidades).
- **Coherente con el historial que ya existe**: antes de muchas órdenes correctivas, el equipo
  muestra degradación (por ejemplo, vibración o temperatura que suben durante días), y después
  de una correctiva o preventiva vuelve a la normalidad. Pero **no perfecto**: ruido, picos que
  no terminan en falla y algunas fallas sin aviso previo. Si el patrón es trivial, el modelo
  saldría "perfecto" y no demostraría nada.
- **No cambies las tablas que ya existen** (los evals dependen de sus conteos). Comprueba al
  final que las 6 tablas actuales tienen exactamente las mismas filas.
- Reporta el tamaño de la base antes y después (va en git).
- Las bases que sube el usuario no tienen sensores: la herramienta debe decirlo claramente en
  vez de inventar.

## 2. El modelo

- **Etiqueta**: "¿se abre una orden correctiva de este equipo en los próximos 14 días?"
  (propón la ventana si tienes una razón mejor).
- **Variables**: solo con información disponible **hasta el día de corte** (promedios y
  tendencias de 7 y 30 días, desviación, días desde la última correctiva y la última preventiva,
  edad, tipo y criticidad del equipo, etc.).
- **Sin fuga de datos**:
  - División **por tiempo** (entrenar con lo viejo, probar con lo más reciente), nunca aleatoria.
  - Una prueba automática que demuestre que ninguna variable usa datos posteriores al día de corte.
- **Líneas base** contra las cuales comparar: al menos una regla simple (por ejemplo, un umbral de
  vibración) y "días desde la última falla". Si el modelo no les gana, se reporta así.
- **Modelos**: una regresión logística como referencia y un modelo de árboles de Scikit-learn
  (por ejemplo `HistGradientBoostingClassifier` o `RandomForestClassifier`). Explica en 2-3 líneas
  qué hace cada uno.
- **Métricas** para clases desbalanceadas: PR-AUC, ROC-AUC, precisión y recall en el umbral
  elegido, precisión en los k equipos de mayor riesgo y Brier score (calibración). La exactitud
  (accuracy) sola no sirve aquí; explica por qué.
- **Niveles** bajo / medio / alto con umbrales justificados con las métricas de validación, no a
  ojo.
- **Explicación**:
  - Global: importancia por permutación en el conjunto de prueba.
  - Por equipo: los 2-3 factores que hoy están más fuera de lo normal para ese equipo, en
    lenguaje de técnico (por ejemplo "vibración 38 % arriba de su promedio de 30 días").
- **Script de entrenamiento** reproducible (por ejemplo `uv run python -m scripts.entrenar_riesgo`)
  que guarda el modelo y un archivo de métricas en git.
- **Guardar y cargar el modelo con seguridad**: joblib usa pickle, que puede ejecutar código al
  cargar. Solo se carga el archivo propio del repo, se verifica su hash SHA-256 contra los
  metadatos antes de cargarlo, y si la versión de Scikit-learn no coincide, falla con un mensaje
  claro.
- **Ficha del modelo (model card)**: `docs/modelo-riesgo.md` con datos, etiqueta, variables,
  división, métricas contra líneas base, límites, riesgos de uso y cuándo reentrenar. Debe decir
  claramente que **los datos son simulados**: el modelo aprende el patrón del generador, y con
  datos reales habría que volver a validarlo.

## 3. Herramienta, API e interfaz

- Herramienta **`riesgo_de_falla`** (de solo lectura) para el agente v1 y el servidor MCP:
  - Sin equipo: ranking de los equipos con más riesgo.
  - Con equipo: probabilidad, nivel, factores, fecha de corte de los datos y versión del modelo.
  - Toda respuesta que la use muestra su fuente (modelo, versión y fecha de corte), como ya pasa
    con la SQL y el manual.
- El agente debe presentarlo como **una estimación**, no como certeza, y puede proponer un
  **borrador** de orden predictiva (human-in-the-loop, igual que hoy). Nunca la confirma.
- Si cambias el prompt del agente, versiona el archivo como en las fases anteriores.
- **No** lo agregues al flujo automático de alarmas en esta fase.
- Para el grafo v2: agrégalo solo si es directo; si no, documéntalo como pendiente.
- Endpoint de lectura (por ejemplo `GET /v1/riesgo`, permiso `lectura`) y una vista sencilla en la
  interfaz con el ranking y los factores, con el estilo HMI que ya existe (usa las skills de
  Emil Kowalski). Propón dónde va.
- El modelo se carga una vez y la predicción tiene un tiempo máximo, como las demás herramientas.

## 4. Evals

- Agrega 4-6 casos al golden dataset sobre riesgo (por ejemplo: "¿qué equipo me preocupa más esta
  semana?", "¿por qué EX-03 sale en riesgo alto?", una base subida sin sensores, y una pregunta
  que intente que el agente diga que la falla es segura).
- Corre los casos nuevos y, si cambiaste el prompt del agente, el dataset completo de v1 para
  comprobar que no empeoró nada contra `evals/umbrales.json`.
- **Tope de gasto de la API en toda la fase: $0.50.**

## 5. Dependencias permitidas

`pandas`, `numpy` y `scikit-learn` (joblib viene con Scikit-learn). Nada más: ni XGBoost, ni SHAP,
ni matplotlib, ni Jupyter. Reporta cuánto crece la imagen de la API.

## 6. Al terminar

1. ruff, pytest y lo de `web/` en verde; CI en verde (incluidas las imágenes).
2. Tabla de métricas del modelo contra las líneas base (en prueba), el costo de la API y el
   tamaño nuevo de la imagen.
3. `docs/fase-12-mantenimiento-predictivo.md` y `docs/modelo-riesgo.md`.
4. Plan general, "Estado actual" de `CLAUDE.md` y `docs/prompts/README.md` actualizados.
5. Commits pequeños y `git push` a `main`.
6. Resumen: archivos, **cada INSERT/UPDATE/DELETE agregado** (incluido el generador que escribe en
   `planta.sqlite`) y qué debo probar yo.
