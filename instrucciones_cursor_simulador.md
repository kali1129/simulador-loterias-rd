# Instrucciones para Cursor AI — Simulador Físico Headless Súper Kino TV
## Documento de implementación paso a paso · CPU-Only · Linux · Sin GPU · Sin RNG

---

## Contexto del proyecto

Estás construyendo un simulador físico headless de un sorteo de lotería tipo Keno. El entorno
es un VPS Oracle Free Tier (ARM64, Linux Ubuntu 22.04, sin GPU). La aleatoriedad del sistema
emerge exclusivamente de la física de cuerpos rígidos: 80 esferas de poliuretano dentro de un
cilindro acrílico, mezcladas por un campo de aire turbulento, donde la bola que primero cruce
el umbral del tubo de succión es la extraída. No existe ningún algoritmo RNG involucrado en
la selección del resultado.

El documento de referencia de arquitectura es `arquitectura_motor_fisica_headless.md`.
Léelo antes de escribir cualquier línea de código.

---

## Restricciones absolutas (no negociables)

- NO usar `random.choice`, `random.shuffle`, `numpy.random`, ni ninguna función de
  selección aleatoria para determinar qué bola sale.
- NO usar WebGL, Unity, Unreal, Three.js, ni ningún motor con dependencias gráficas.
- NO instalar paquetes que requieran GPU (CUDA, OpenGL, Vulkan bindings).
- NO usar hilos (threading) dentro del bucle del motor físico; Rapier es single-thread
  por diseño en el binding Python.
- Todo número que salga como resultado debe ser consecuencia directa de la física
  simulada, nunca de una decisión algorítmica directa.

---

## Stack tecnológico requerido

```
Python          3.11+
rapier3d        última versión estable en PyPI
numpy           solo para operaciones vectoriales de soporte (NO para RNG)
opensimplex     implementación Python del ruido Simplex 3D (sin dependencias C)
psycopg2-binary para persistencia en PostgreSQL
pytest          para el suite de validación estadística
scipy           solo para las pruebas chi-cuadrado y correlación
```

Verificar que `rapier3d` esté disponible en PyPI para ARM64 Linux antes de continuar.
Si no hay wheel para ARM64, usar el fallback: `pybullet` con las mismas interfaces.

---

## Estructura de directorios a crear

```
superkino_simulator/
├── README.md
├── requirements.txt
├── config.py                    # Constantes físicas y parámetros del sistema
├── entropy/
│   └── collector.py             # Recolector de entropía del entorno
├── physics/
│   ├── world.py                 # Construcción del mundo físico (cilindro, difusor)
│   ├── balls.py                 # Creación y propiedades de las 80 esferas
│   ├── force_field.py           # Campo de fuerza vectorial (turbulencia procedural)
│   └── suction.py               # Detector del mecanismo de subción
├── simulation/
│   ├── runner.py                # Orquestador del bucle principal del sorteo
│   └── draw.py                  # Ciclo completo de un sorteo: init → mezcla → extracción
├── persistence/
│   └── repository.py            # Escritura de resultados en PostgreSQL
├── validation/
│   └── statistical_tests.py     # Suite de pruebas Chi-cuadrado, serial, gap test
└── main.py                      # Punto de entrada CLI
```

---

## Paso 1 — `config.py`

Definir todas las constantes físicas como variables con nombre explícito.
No usar números mágicos en ningún otro archivo.

Constantes a definir:

```
# Geometría
CYLINDER_RADIUS_M       = 0.300
CYLINDER_HEIGHT_M       = 0.500
BALL_RADIUS_M           = 0.020
BALL_DIAMETER_M         = 0.040
SUCTION_TUBE_RADIUS_M   = 0.022
SUCTION_TUBE_Y_MIN      = 0.440
SUCTION_TUBE_Y_MAX      = 0.500
ACRYLIC_WALL_THICKNESS  = 0.003

# Propiedades físicas de las bolas
BALL_MASS_NOMINAL_KG    = 0.0045
BALL_MASS_TOLERANCE_KG  = 0.000005
BALL_MASS_SIGMA_KG      = BALL_MASS_TOLERANCE_KG / 3.0

# Materiales de colisión
RESTITUTION_BALL_ACRYLIC = 0.68
RESTITUTION_BALL_BALL    = 0.65
RESTITUTION_BALL_FLOOR   = 0.50
FRICTION_BALL_ACRYLIC    = 0.22
FRICTION_BALL_BALL       = 0.35
FRICTION_BALL_FLOOR      = 0.40

# Motor físico
FIXED_DT_S              = 1.0 / 120.0
MAX_SUBSTEPS            = 5
SOLVER_ITERATIONS       = 8
CCD_VELOCITY_THRESHOLD  = 1.5   # m/s — activar CCD solo sobre este umbral

# Campo de fuerza de aire
AIR_DENSITY_KG_M3       = 1.225
BALL_DRAG_COEFFICIENT   = 0.47
BALL_CROSS_SECTION_M2   = 3.14159 * (BALL_RADIUS_M ** 2)
BASE_UPLIFT_FACTOR      = 1.4    # F_base = masa × g × factor
SIMPLEX_SPATIAL_FREQ    = 0.8    # m⁻¹
SIMPLEX_MAGNITUDE_RATIO = 0.30   # ±30% de F_base
VORTEX_MAGNITUDE_RATIO  = 0.20   # 20% de F_base

# Sorteo
N_BALLS                 = 80
N_DRAWS                 = 20
PREMIX_DURATION_S       = 12.0
INTER_DRAW_PAUSE_S      = 3.5
DROP_HEIGHT_MIN_M       = 0.500
DROP_HEIGHT_MAX_M       = 0.650
```

---

## Paso 2 — `entropy/collector.py`

Implementar la clase `EntropyCollector` con un único método público: `get_seed_bytes() -> bytes`.

Internamente debe combinar tres fuentes:

**Fuente 1 — Reloj de alta resolución**
Leer `time.time_ns()`. Esto captura variaciones de nanosegundos causadas por la carga
del SO, interrupciones del kernel y temperatura del CPU.

**Fuente 2 — Dirección de memoria (ASLR)**
Ejecutar `id(object())` en CPython para obtener la dirección heap del objeto recién creado.
El ASLR del kernel Linux randomiza el espacio de memoria en cada ejecución del proceso.

**Fuente 3 — Temperatura del CPU**
Leer el archivo `/sys/class/thermal/thermal_zone0/temp` si existe.
Si no existe (algunos VPS no lo exponen), usar `os.getpid()` como fallback.
El valor crudo en milicelsius varía continuamente.

**Combinación**
XOR de los tres valores empaquetados como enteros de 64 bits → pasar por SHA-256.
El resultado son 32 bytes de semilla de alta entropía.

**Derivación de semilla por bola**
Método adicional: `get_ball_seed(ball_index: int) -> bytes`
Implementar como SHA-256(seed_global ∥ ball_index.to_bytes(2, 'big')).
Este método se usa para generar posición y masa de cada bola individualmente.

---

## Paso 3 — `physics/world.py`

Implementar la clase `PhysicalWorld` que construye el mundo de Rapier.

**Método `build() -> RigidBodySet, ColliderSet`**

Crear los siguientes colliders estáticos (RigidBodyType::Fixed):

1. **Pared del cilindro**: collider cilíndrico hueco.
   - Si Rapier no soporta cilindro hueco directo, construir como 24 segmentos de cajas
     rectangulares delgadas dispuestas en círculo (polígono aproximado).
   - Radio: `CYLINDER_RADIUS_M`, alto: `CYLINDER_HEIGHT_M`
   - Material: restitución `RESTITUTION_BALL_ACRYLIC`, fricción `FRICTION_BALL_ACRYLIC`

2. **Difusor (piso)**: un plano estático en Y=0.
   - Material: restitución `RESTITUTION_BALL_FLOOR`, fricción `FRICTION_BALL_FLOOR`

3. **Cúpula superior**: semiesfera estática en Y = `CYLINDER_HEIGHT_M`.
   - Aproximar como una esfera completa con la mitad incrustada en Y > `CYLINDER_HEIGHT_M`.
   - Material: igual que la pared.

4. **Tubo de succión** (collider sensor, no físico):
   - Cylinder con radio `SUCTION_TUBE_RADIUS_M`, centrado en el eje X=0, Z=0.
   - Rango Y: `SUCTION_TUBE_Y_MIN` a `SUCTION_TUBE_Y_MAX`.
   - Marcarlo como **sensor** (intersect_events only, sin respuesta física).
   - Este collider solo detecta qué bolas entran a su volumen; no las detiene.

---

## Paso 4 — `physics/balls.py`

Implementar la función `create_balls(entropy_collector) -> list[BallBody]`.

Para cada bola `i` en rango [0, 79]:

**Posición inicial**
Usar `entropy_collector.get_ball_seed(i)` para derivar `(fx, fy, fz)` en [0.0, 1.0].
Mapear a coordenadas físicas según las fórmulas de la arquitectura.
Verificar que `sqrt(x²+z²) < CYLINDER_RADIUS_M - BALL_RADIUS_M`.
Si viola la restricción, reducir el radio de dispersión en 5% e iterar.

**Masa**
Derivar de `get_ball_seed(i + 100)` (offset para independencia de la posición).
Aplicar distribución gaussiana con `mu=BALL_MASS_NOMINAL_KG`, `sigma=BALL_MASS_SIGMA_KG`.
Clampear al rango `[nominal - tolerance, nominal + tolerance]`.
Verificar unicidad: si dos masas difieren en menos de `1e-7 kg`, aplicar offset de `1e-7 kg`.

**Propiedades de colisión**
Restitución: `RESTITUTION_BALL_BALL` (para colisiones bola-bola)
Fricción: `FRICTION_BALL_BALL`
Activar CCD en la bola si su velocidad esperada puede superar `CCD_VELOCITY_THRESHOLD`.

**Estructura de datos de retorno**
`BallBody` debe contener: `ball_id (int)`, `rigid_body_handle`, `collider_handle`, `mass_kg (float)`.

---

## Paso 5 — `physics/force_field.py`

Implementar la clase `TurbulentForceField`.

**Constructor**
Recibe `time_offset_ns: int` (los nanosegundos del reloj al inicio del sorteo).
Este valor es el que hace que el campo de fuerza sea diferente en cada sorteo.

**Método `compute_force(position, velocity, mass_kg, t_elapsed_s) -> (fx, fy, fz)`**

Calcular la fuerza neta que el campo de aire ejerce sobre una bola en `position`
con `velocity` actual, en el instante `t_elapsed_s` del sorteo.

La fuerza neta tiene cuatro componentes. Implementar cada una por separado:

**Componente 1 — Fuerza base ascendente (F_base)**
```
F_base_y = mass_kg × 9.81 × BASE_UPLIFT_FACTOR
F_base   = (0, F_base_y, 0)
```

**Componente 2 — Ruido Simplex (F_simplex)**
Usar la librería `opensimplex`.
Evaluar `noise3(x * SIMPLEX_SPATIAL_FREQ, y * SIMPLEX_SPATIAL_FREQ, t_phase)`
donde `t_phase = (time_offset_ns / 1e9 + t_elapsed_s) * 0.5`.
Evaluar para los tres ejes con offsets distintos (usar seeds 0, 1000, 2000 para X, Y, Z).
Escalar resultado (rango [-1,1]) por `F_base_y × SIMPLEX_MAGNITUDE_RATIO`.

**Componente 3 — Vórtice tangencial (F_vortex)**
```
r_vec    = vector desde eje central (0,0,0) a (x, 0, z) de la bola
tangente = perpendicular a r_vec en el plano XZ = (-z, 0, x) normalizado
F_vortex = tangente × (F_base_y × VORTEX_MAGNITUDE_RATIO)
```

**Componente 4 — Arrastre aerodinámico (F_drag)**
```
v_rel    = velocidad de la bola relativa al campo base (restar velocidad del flujo)
speed    = magnitud de v_rel
F_drag   = -v_rel_normalizado × (0.5 × AIR_DENSITY × speed² × BALL_DRAG_COEFFICIENT × BALL_CROSS_SECTION)
```

**Fuerza total**
```
F_total = F_base + F_simplex + F_vortex + F_drag
```
La gravedad ya la aplica Rapier internamente; NO sumarla aquí.

---

## Paso 6 — `physics/suction.py`

Implementar la clase `SuctionDetector`.

**Método `check(balls: list[BallBody], physics_world) -> Optional[int]`**

En cada tick del motor, evaluar para cada bola:

```
Condición 1 — Proximidad al eje del tubo:
  dist_eje = sqrt(ball.x² + ball.z²)
  SI dist_eje > SUCTION_TUBE_RADIUS_M → continuar al siguiente

Condición 2 — Rango de altura:
  SI ball.y < SUCTION_TUBE_Y_MIN → continuar al siguiente
  SI ball.y > SUCTION_TUBE_Y_MAX → continuar al siguiente

Condición 3 — Velocidad ascendente:
  SI ball.velocity_y <= 0 → continuar al siguiente

Condición 4 — No extraída previamente:
  SI ball.ball_id en extracted_ids → continuar al siguiente

SI las 4 condiciones son verdaderas:
  → Retornar ball.ball_id como la bola capturada
  → Remover ese cuerpo rígido del mundo físico
```

Si ninguna bola cumple todas las condiciones en este tick, retornar `None`.

**Estado interno**
Mantener un set `extracted_ids: set[int]` que acumula las bolas ya extraídas.
Resetear en cada nuevo sorteo.

---

## Paso 7 — `simulation/draw.py`

Implementar la clase `DrawSimulation` que orquesta un sorteo completo.

**Método `run() -> DrawResult`**

Secuencia de estados (Máquina de Estados Finitos):

```
ESTADO 1: INIT
  - Instanciar EntropyCollector y capturar semilla
  - Construir PhysicalWorld
  - Instanciar TurbulentForceField con time_offset del entropy collector
  - Crear las 80 bolas con create_balls()
  - Instanciar SuctionDetector
  - Registrar timestamp de inicio

ESTADO 2: PRE_MIX
  - Bucle de ticks durante PREMIX_DURATION_S segundos
  - En cada tick:
      a. Calcular fuerza para cada bola y aplicarla al motor
      b. Avanzar el motor un paso: world.step()
  - Propósito: destruir cualquier orden inicial de las bolas

ESTADO 3: EXTRACTION_LOOP (repetir 20 veces)
  - Sub-estado MIXING:
      Ejecutar ticks durante INTER_DRAW_PAUSE_S segundos
      En cada tick: aplicar campo de fuerza + step()
  - Sub-estado DETECT:
      En cada tick, llamar SuctionDetector.check()
      Si retorna un ball_id:
        → Registrar (ball_id, orden_extraccion, timestamp_tick)
        → Continuar al siguiente ciclo del EXTRACTION_LOOP

ESTADO 4: COMPLETE
  - Construir DrawResult con la lista de 20 ball_ids en orden de extracción
  - Incluir metadatos: duracion_total_s, semilla_entropia_hex, timestamp_inicio
```

**Estructura `DrawResult`**
```
draw_id:          UUID generado al inicio
timestamp:        datetime UTC del sorteo
numbers:          list[int] — los 20 números en orden de extracción (1-indexed: ball_id + 1)
entropy_seed_hex: str — representación hex de los 32 bytes de semilla (para auditoría)
duration_s:       float — duración total de la simulación
physics_ticks:    int — total de ticks ejecutados
```

---

## Paso 8 — `simulation/runner.py`

Implementar la clase `SimulationRunner`.

**Modo headless batch**
Método `run_batch(n_draws: int) -> list[DrawResult]`
Ejecutar `n_draws` sorteos consecutivos.
Cada sorteo crea un nuevo `DrawSimulation` (nuevas condiciones iniciales).
Registrar progreso cada 100 sorteos en el log.

**Modo único**
Método `run_single() -> DrawResult`
Ejecutar un solo sorteo y retornar el resultado.

**Logging**
Usar el módulo `logging` estándar de Python.
Nivel INFO para sorteos completados.
Nivel DEBUG para ticks individuales (desactivado en producción).
Nivel WARNING si el tiempo de un tick supera `FIXED_DT_S × 3` (señal de saturación de CPU).

---

## Paso 9 — `persistence/repository.py`

Implementar la clase `DrawRepository`.

**Schema SQL a crear si no existe**
```sql
CREATE TABLE IF NOT EXISTS draw_results (
    draw_id         UUID PRIMARY KEY,
    draw_timestamp  TIMESTAMPTZ NOT NULL,
    numbers         SMALLINT[20] NOT NULL,
    entropy_seed    TEXT NOT NULL,
    duration_s      NUMERIC(8,3),
    physics_ticks   INTEGER,
    created_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_numbers_length CHECK (array_length(numbers, 1) = 20)
);

CREATE INDEX IF NOT EXISTS idx_draw_timestamp
    ON draw_results (draw_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_numbers_gin
    ON draw_results USING gin (numbers gin__int_ops);
```

**Método `save(result: DrawResult)`**
INSERT con ON CONFLICT DO NOTHING (idempotente por draw_id).
Usar `psycopg2.extras.execute_values` para batch inserts en modo batch.

**Configuración de conexión**
Leer credenciales de variables de entorno:
`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
Nunca hardcodear credenciales en el código.

---

## Paso 10 — `validation/statistical_tests.py`

Implementar la clase `StatisticalValidator`.

Este módulo valida que el simulador produce aleatoriedad de calidad estadística.
Ejecutarlo después de un batch mínimo de 10,000 sorteos.

**Test 1 — Frecuencia uniforme (Chi-cuadrado)**
```
Contar apariciones de cada número [1..80] en todos los sorteos.
Frecuencia esperada = (n_sorteos × 20) / 80 = n_sorteos × 0.25
Aplicar scipy.stats.chisquare
Umbral de aprobación: p_value > 0.05
```

**Test 2 — Independencia serial**
```
Para cada par de sorteos consecutivos (N, N+1):
  Calcular correlación de Pearson entre los vectores de 20 números
Promediar todas las correlaciones
Umbral de aprobación: |r_promedio| < 0.01
```

**Test 3 — Gap test (análisis de intervalos)**
```
Para cada número [1..80]:
  Calcular la distancia (en sorteos) entre apariciones consecutivas
  Ajustar distribución geométrica con p = 20/80 = 0.25
  Aplicar Kolmogorov-Smirnov test
Umbral de aprobación: p_value > 0.05 en al menos 95% de los números
```

**Método `run_all(results: list[DrawResult]) -> ValidationReport`**
Ejecutar los tres tests y retornar un reporte con: `passed: bool`, `details: dict`.

---

## Paso 11 — `main.py`

Punto de entrada CLI con tres comandos:

```
python main.py single
  → Ejecutar un sorteo, imprimir los 20 números y el draw_id

python main.py batch --count 10000
  → Ejecutar N sorteos en batch, guardar en PostgreSQL

python main.py validate --min-draws 10000
  → Leer resultados de PostgreSQL y ejecutar el suite estadístico
  → Imprimir reporte de aprobación/fallo con valores p
```

---

## Paso 12 — `requirements.txt`

```
rapier3d
opensimplex
numpy
psycopg2-binary
scipy
pytest
```

---

## Orden de implementación recomendado para Cursor

Implementar en este orden exacto para poder testear cada capa antes de continuar:

```
1.  config.py                         (sin dependencias)
2.  entropy/collector.py              (solo stdlib)
3.  physics/world.py                  (requiere rapier3d)
4.  physics/balls.py                  (requiere config + entropy)
5.  physics/force_field.py            (requiere config + opensimplex)
6.  physics/suction.py                (requiere config)
7.  simulation/draw.py                (integra todo lo anterior)
8.  simulation/runner.py              (wrappea draw.py)
9.  persistence/repository.py        (requiere psycopg2)
10. validation/statistical_tests.py  (requiere scipy)
11. main.py                           (integra todo)
```

Después de implementar cada módulo, escribir un test unitario mínimo en `tests/` que
verifique que el módulo funciona antes de continuar al siguiente.

---

## Prueba de humo (smoke test) al terminar

Ejecutar la siguiente secuencia para verificar que el sistema funciona end-to-end:

```bash
# 1. Instalar dependencias
pip install -r requirements.txt

# 2. Verificar que rapier3d importa correctamente
python -c "import rapier3d; print('Rapier OK')"

# 3. Ejecutar un sorteo único
python main.py single

# Salida esperada:
# Draw ID: <uuid>
# Numbers: [X, X, X, X, X, X, X, X, X, X, X, X, X, X, X, X, X, X, X, X]
# Duration: XX.Xs | Ticks: XXXXX

# 4. Ejecutar 1,000 sorteos batch
python main.py batch --count 1000

# 5. Validar estadísticas (con 1,000 sorteos es orientativo; 10,000 para resultado definitivo)
python main.py validate --min-draws 1000
```

---

## Señales de error comunes y cómo resolverlas

| Error | Causa probable | Acción |
|---|---|---|
| `ImportError: rapier3d` | No hay wheel para ARM64 | Cambiar a `pybullet` con misma interfaz |
| Todas las bolas caen al piso | `F_base_y` insuficiente | Aumentar `BASE_UPLIFT_FACTOR` a 1.8 |
| Ninguna bola es succionada | Tubo demasiado estrecho o altura incorrecta | Aumentar `SUCTION_TUBE_RADIUS_M` a 0.025 |
| CPU > 90% constante | `SOLVER_ITERATIONS` muy alto | Reducir de 8 a 4 |
| Tunneling detectado | `FIXED_DT_S` muy alto | Reducir a `1/240` |
| p_value < 0.05 en chi-cuadrado | Sesgo espacial en campo de viento | Revisar simetría de `F_vortex` |
| Correlación serial alta | Semilla de entropía insuficiente | Añadir temperatura de CPU como tercera fuente |


---

## Documentos de referencia técnica — Cuándo y cómo usarlos

Tienes tres PDFs de arquitectura en el contexto del proyecto. Cursor debe consultarlos
en momentos específicos del desarrollo, no de forma genérica. A continuación se detalla
qué extraer de cada uno y en qué paso hacerlo.

---

### PDF 1 — `Extraccio_n_Datos_Su_per_Kino_TV.pdf`

**Cuándo consultarlo**: Paso 9 (`persistence/repository.py`) y Paso 10 (`validation/statistical_tests.py`).

**Qué extraer de él**:

- El esquema DDL exacto de la tabla `vectores_historicos` con el tipo `SMALLINT[20]`,
  la constraint `chk_integridad_vectorial` y el índice GIN usando `gin__int_ops`.
  Úsalo como referencia directa para el schema SQL del Paso 9.

- La lógica del `UPSERT` con `ON CONFLICT (fecha_emision) DO UPDATE` y el uso de
  `psycopg2.extras.execute_values` con `page_size=2000`. Replicar ese patrón exacto
  en `repository.py`.

- La Vista Materializada `mv_distribucion_frecuencias` con el operador `unnest()`.
  Crear esa vista después de persistir los primeros resultados; será la fuente de datos
  para el Test 1 de frecuencia uniforme en `statistical_tests.py`.

- Los operadores vectoriales de PostgreSQL `&&` (overlap) y `@>` (containment) con
  índice GIN. Implementarlos como métodos de consulta opcionales en `repository.py`
  para análisis posterior.

- La estrategia de `REFRESH MATERIALIZED VIEW CONCURRENTLY` para no bloquear lecturas
  durante la actualización. Llamarla al final de cada batch en `runner.py`.

---

### PDF 2 — `Gemelo_Digital_Su_per_Kino_TV__Especificaciones_Te_cnicas.pdf`

**Cuándo consultarlo**: Pasos 3, 4, 5 y 6 (`physics/world.py`, `balls.py`, `force_field.py`, `suction.py`).

**Qué extraer de él**:

- **Paso 3 (`world.py`)**: Las dimensiones físicas exactas del chasis Smartplay Viper Keno:
  ancho 1.52–1.77m, profundidad 0.38–0.50m, cámara de acrílico transparente de 12.7mm
  a 19.05mm de grosor. Usar para dimensionar correctamente los colliders estáticos.
  El carril en forma de "Z" en el flanco derecho no se modela físicamente (es estético),
  pero la geometría de la cúpula superior sí debe coincidir con la cámara esférico-cilíndrica.

- **Paso 4 (`balls.py`)**: La tabla completa de propiedades físicas de las bolas:
  diámetro 40.0mm, material espuma de poliuretano, masa inercial `4.5 × 10⁻³ kg`,
  coeficiente de restitución `e = 0.68`, fricción dinámica `μk = 0.22` (acrílico) y
  `0.35` (espuma-espuma). Estos son los valores definitivos para los Physics Materials.
  También la capacidad de extracción: 22 esferas máximo hardware, limitado a 20 por
  lógica del SmartController — justifica el techo de `N_DRAWS = 20` en `config.py`.

- **Paso 5 (`force_field.py`)**: La ecuación de arrastre aerodinámico completa:
  `F_d = ½ × ρ × v_rel² × C_d × A` con `ρ = 1.225 kg/m³`, `C_d = 0.47`,
  `A = π × 0.02² ≈ 0.001256 m²`. Estos son los parámetros exactos a usar en
  `compute_force()`. El PDF también describe el uso de ruido Simplex 3D para modular
  el vector base `v_rel` — confirma la elección de `opensimplex` en el stack.

- **Paso 6 (`suction.py`)**: La descripción del actuador cinemático y la transición de
  estado `RigidBody Dynamic → Spline Path Following` al momento de la captura.
  En la implementación headless esto se traduce en: cuando se detecta la bola en el
  umbral del tubo, removerla del mundo físico de Rapier (equivalente funcional).
  El PDF confirma que la bola seleccionada es aquella que el flujo turbulento lleva
  naturalmente al umbral — valida la lógica del `SuctionDetector`.

---

### PDF 3 — `Simulador_SuperKINO_TV__Recopilacio_n_de_Datos.pdf`

**Cuándo consultarlo**: Pasos 1, 4, 7 y 10 (`config.py`, `balls.py`, `simulation/draw.py`, `validation/statistical_tests.py`).

**Qué extraer de él**:

- **Paso 1 (`config.py`)**: La cronometría exacta de la Máquina de Estados Finitos
  documentada en la Sección 6 del PDF: pre-mezcla de 10–15 segundos (usar 12s como
  valor nominal), intervalo entre extracciones de 3–5 segundos (usar 3.5s).
  El diagrama de flujo exacto:
  `Estado_Apertura → Caida_Gravedad → Activacion_Viento → PreMezcla(12s) →`
  `Bucle×20: Succion(1s) → Retencion_RFID(0.5s) → Liberacion(2s) → Espera(4s)`
  Mapear cada estado a una constante en `config.py`.

- **Paso 4 (`balls.py`)**: La Sección 3 especifica que la masa de las bolas fluctúa
  entre 2.7g y 4.5g según el volumen de poliuretano y el encapsulado RFID, y que
  debe ser **estrictamente uniforme** en las 80 bolas para garantizar equiprobabilidad
  geométrica. Esto confirma que la variación gaussiana debe ser microscópica
  (tolerancia de manufactura, no diferencias intencionales grandes).
  También confirma el coeficiente de restitución en rango `0.85–0.90` para bola-bola
  — **nota**: este PDF da un valor distinto al PDF 2 (0.68 vs 0.85–0.90). Usar
  `0.68` del PDF 2 (es la fuente más conservadora y proviene de la ficha técnica
  de Smartplay; el PDF 3 puede estar midiendo un escenario diferente).

- **Paso 7 (`simulation/draw.py`)**: La Sección 8 documenta la arquitectura de
  "Sorteo Predeterminado con Física Coreografiada" que este simulador invierte:
  mientras el PDF 3 la recomienda para garantizar resultados, este proyecto la rechaza
  deliberadamente. Leer esta sección para entender exactamente qué NO hacer y por qué
  la física pura es la elección arquitectónica de este proyecto. Sirve como referencia
  de contraste.

- **Paso 10 (`statistical_tests.py`)**: La Sección 7 define las tres metodologías de
  validación exactas que debe implementar `StatisticalValidator`:
  Chi-cuadrado de frecuencia uniforme con valor esperado `25% (20/80)`,
  prueba de independencia serial, y Gap Test con distribución geométrica sin memoria.
  El PDF también especifica el umbral de margen de error aceptable: `< 0.001%` tras
  10 millones de sorteos silenciosos. Para el desarrollo usar 100,000 como mínimo
  práctico antes de producción.

---

### Resumen de uso por paso

| Paso | Módulo | PDF a consultar |
|---|---|---|
| 1 | `config.py` | PDF 3 — cronometría FSM, constantes de tiempo |
| 3 | `physics/world.py` | PDF 2 — dimensiones físicas Viper Keno |
| 4 | `physics/balls.py` | PDF 2 (materiales) + PDF 3 (masa uniforme, restitución) |
| 5 | `physics/force_field.py` | PDF 2 — ecuación F_drag completa, Simplex |
| 6 | `physics/suction.py` | PDF 2 — lógica del actuador neumático |
| 7 | `simulation/draw.py` | PDF 3 — FSM completa, diagrama de flujo de estados |
| 9 | `persistence/repository.py` | PDF 1 — DDL, UPSERT, índice GIN |
| 10 | `validation/statistical_tests.py` | PDF 1 (vista materializada) + PDF 3 (metodologías) |

