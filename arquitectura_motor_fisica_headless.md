# Arquitectura del Motor de Física Headless — Súper Kino TV
## CPU-Only · Linux Headless · Sin GPU · Sin RNG

---

## 1. Selección del Motor de Física

### Matriz de evaluación comparativa

| Motor | Lenguaje núcleo | Colisión densa (80 esferas) | CCD nativo | Headless CPU | Binding Python | Veredicto |
|---|---|---|---|---|---|---|
| **Rapier.rs** | Rust | PGS con warm-starting | Speculative Contacts | Nativo | `rapier3d` (pypi) | ✅ Elegido |
| PyBullet | C++ / Python GIL | Iterativo, GIL penaliza | Raycast por objeto | Sí | Nativo | ⚠️ Lento en bucle |
| Jolt Physics | C++ | XPBD multi-thread | Sí | Sí | Binding experimental | ⚠️ Inestable |
| Cannon.js | JavaScript | Hilo único JS | No nativo | Node.js requerido | N/A | ❌ Descartado |
| Bullet3 (C++) | C++ | Sí | Sí | Sí | Overhead de binding | ⚠️ Segunda opción |

### Por qué Rapier.rs es la elección correcta

- Su integrador usa **Projected Gauss-Seidel (PGS) con warm-starting**: converge en pocas iteraciones para escenas de colisión densa sin explotar el costo computacional.
- **CCD por Speculative Contacts**: más eficiente que raycast por objeto. Predice la colisión en el siguiente tick sin bisección de trayectoria completa.
- Compilado a binario nativo Rust: cero overhead de VM ni de intérprete en el bucle físico crítico.
- Modelo de memoria determinista: el estado del mundo físico es un struct contiguo en heap, maximizando la localidad de caché en CPU.

---

## 2. Configuración del Fixed Time Step en CPU Limitada

### El problema del tunneling

Una esfera de 40mm a velocidad pico estimada de ~3 m/s recorre **25mm por tick** a 120 Hz. Sin CCD, en un tick puede cruzar la pared del cilindro (espesor ~12mm) completamente sin registrar colisión.

### Solución: desacoplamiento de la física del tiempo real

```
Arquitectura de bucle temporal:

  ┌─────────────────────────────────────────────────────┐
  │  Reloj del sistema (wall clock)                     │
  │  Resolución: nanosegundos via time.time_ns()        │
  └───────────────────┬─────────────────────────────────┘
                      │ acumulador de tiempo
                      ▼
  ┌─────────────────────────────────────────────────────┐
  │  FIXED TIME STEP: Δt = 1/120 s = 8.33 ms           │
  │  El bucle consume el acumulador en pasos fijos.     │
  │  Si el CPU es lento, ejecuta múltiples pasos        │
  │  en un mismo ciclo para ponerse al día.             │
  │  Límite de pasos por ciclo: 5 (evita espiral        │
  │  de muerte si el CPU se satura).                    │
  └───────────────────┬─────────────────────────────────┘
                      │ estado físico interpolado
                      ▼
  ┌─────────────────────────────────────────────────────┐
  │  REGISTRO DE SALIDA                                 │
  │  Posición (x,y,z) de cada bola al frame final       │
  │  Velocidad escalar para detectar umbral de subción  │
  └─────────────────────────────────────────────────────┘
```

### Parámetros del motor para Oracle Free Tier (CPU limitada)

| Parámetro | Valor | Justificación |
|---|---|---|
| `fixed_dt` | `1/120 s` | Previene tunneling; 120 Hz en CPU pura es viable para 80 esferas |
| `max_substeps` | `5` | Techo para evitar espiral de muerte si el tick tarda más de `fixed_dt` |
| Iteraciones del solucionador | `8` | Balance entre precisión y costo. Reducir a `4` si CPU > 80% |
| CCD activado | Solo esferas con velocidad > `1.5 m/s` | Activa CCD solo donde hay riesgo real; el resto usa integración estándar |
| Gravity | `(0, -9.81, 0) m/s²` | Estándar; el campo de viento lo sobreescribirá en dirección positiva Y |

### Estimación de carga computacional

```
80 esferas × 8 iteraciones PGS × 120 Hz = ~76,800 operaciones/segundo

Benchmark de referencia en ARM Cortex-A55 (similar al Free Tier de Oracle):
  Rapier.rs headless: ~800,000 operaciones PGS/segundo

Margen de seguridad: ~10x — el sistema no ahoga el CPU.
```

---

## 3. Inyección de Entropía y Teoría del Caos

### Principio arquitectónico

El sistema no usa RNG para elegir resultados. Usa entropía del entorno para definir **condiciones iniciales microscópicamente distintas** en cada sorteo. El determinismo caótico del motor físico amplifica esas diferencias hasta producir resultados macroscópicamente impredecibles.

### Fuentes de entropía del entorno (sin PRNG)

```
Fuente de entropía          Cómo se extrae
──────────────────────────  ──────────────────────────────────────────────────
Reloj de alta resolución    time.time_ns() → resolución ~nanosegundo
                            Varía por carga del SO, interrupciones, temperatura
                            del CPU y estado del planificador de procesos.

Dirección de memoria ASLR   id(object()) en CPython devuelve la dirección heap
                            El ASLR del kernel Linux randomiza el espacio de
                            memoria en cada ejecución del proceso.

Temperatura del CPU         Leída de /sys/class/thermal/thermal_zone*/temp
                            Varía continuamente; introduce deriva no predecible.

Combinación                 SHA-256(ts_ns XOR mem_addr XOR cpu_temp_raw)
                            → 32 bytes de semilla de alta entropía
```

> **Nota crítica**: estos bytes NO generan los números ganadores. Generan las condiciones físicas de inicio. El resultado emerge de la física.

---

### Capa 1 — Dispersión de posición inicial (X, Y, Z)

**Objetivo**: que las 80 bolas no caigan desde posiciones simétricas. Una diferencia de 1mm en la posición inicial produce trayectorias completamente divergentes después de ~0.5 segundos de turbulencia.

```
Para cada bola i ∈ [0, 79]:

  semilla_i = SHA-256(semilla_global ∥ i)

  fx = bytes[0:4] / 0xFFFFFFFF   → normalizado a [0.0, 1.0]
  fy = bytes[4:8] / 0xFFFFFFFF
  fz = bytes[8:12] / 0xFFFFFFFF

  x = (fx * 2 - 1) × (R_cámara - 2×r_bola)
  y = 0.500 + fy × 0.150          # altura de caída: 50–65 cm sobre difusor
  z = (fz * 2 - 1) × (R_cámara - 2×r_bola)

  Restricción de validez: √(x²+z²) < (R_cámara - r_bola)
  Si viola la restricción → reducir radio de dispersión en 5% y recalcular
```

**Parámetros físicos del cilindro:**

| Variable | Valor | Fuente |
|---|---|---|
| `R_cámara` (radio interno) | `0.300 m` | Estimado de geometría Viper Keno |
| `r_bola` (radio) | `0.020 m` | Especificación 40mm Smartplay |
| Rango altura `y` | `0.50–0.65 m` | Sobre el difusor de aire |

---

### Capa 2 — Variación de masa con tolerancias de manufactura

**Objetivo**: modelar la variación real de las bolas de poliuretano RFID. Una diferencia de 0.005g entre dos bolas produce trayectorias divergentes bajo el mismo campo de aire.

```
Distribución de masa por bola:

  masa_i ~ Gaussiana(μ=4.500g, σ=0.00167g)

  donde σ = tolerancia / 3  →  regla 3-sigma:
  99.7% de bolas dentro del rango [4.495g, 4.505g]

  Equivalente a la variación de manufactura del encapsulado RFID documentada.

Restricción del motor físico:
  Las 80 masas deben ser estrictamente distintas (no duplicados).
  Si dos masas difieren < 0.0001g → aplicar offset determinista de ±0.0001g.
```

**Impacto en la dinámica:**

```
Diferencia de masa entre bola_A y bola_B: Δm = 0.005g = 5×10⁻⁶ kg

Aceleración diferencial bajo campo de viento F_viento = 0.002 N:
  Δa = F/m_A - F/m_B = 0.002/0.0045 - 0.002/0.00455 ≈ 0.049 m/s²

Divergencia de posición después de 1 segundo:
  Δx = ½ × Δa × t² = ½ × 0.049 × 1 ≈ 24.5mm

→ Dos bolas inicialmente adyacentes están separadas ~25mm tras 1s.
  El caos amplifica esta diferencia exponencialmente.
```

---

### Capa 3 — Campo de fuerza vectorial dinámico (turbulencia procedural)

**Objetivo**: modelar el flujo turbulento del soplador centrífugo sin CFD completo. Se usa un **Campo Vectorial de Fuerzas Procedurales** basado en ruido Simplex 3D con offset temporal.

#### Estructura del campo

```
Campo F(x, y, z, t) = F_base + F_simplex + F_vórtice

Componentes:

  F_base     Vector ascendente estático desde el difusor
             Dirección: (0, +1, 0)
             Magnitud: suficiente para elevar masa_nominal contra gravedad + margen
             F_base_y = m × g × 1.4 = 0.0045 × 9.81 × 1.4 ≈ 0.0618 N

  F_simplex  Ruido Simplex 3D muestreado en la posición de cada bola
             con offset temporal t que avanza con el reloj del sorteo
             Escala de frecuencia espacial: 0.8 m⁻¹ (turbulencia a escala de bola)
             Magnitud pico: ±30% de F_base_y en cada eje
             El offset t = tiempo_sistema_ns × factor_escala
             → el campo nunca repite el mismo patrón entre sorteos

  F_vórtice  Vector tangencial que induce rotación helicoidal
             Dirección: perpendicular al radio desde el eje central
             Magnitud: 20% de F_base_y
             Simula el efecto del difusor con deflectores angulares
```

#### Evaluación del campo en el motor

```
En cada tick físico (Δt = 8.33ms), para cada bola i:

  1. Leer posición actual: p_i = (x_i, y_i, z_i)
  2. Evaluar F_simplex en p_i con offset t_actual
  3. Calcular F_arrastre aerodinámico:
       F_d = ½ × ρ_aire × v_rel² × C_d × A
       ρ_aire = 1.225 kg/m³
       C_d    = 0.47  (esfera)
       A      = π × r_bola² = π × 0.020² ≈ 0.001257 m²
  4. Fuerza neta: F_total = F_base + F_simplex + F_vórtice - F_d + F_gravedad
  5. Aplicar F_total al cuerpo rígido i en Rapier
```

---

## 4. Geometría del Mundo Físico

### Colliders estáticos (no se mueven)

```
Objeto               Tipo de collider     Parámetros
───────────────────  ───────────────────  ─────────────────────────────
Cilindro de acrílico Cylinder (hueco)     Radio: 0.300m, Alto: 0.500m
                     → implementado como  Pared: 3mm (collider de pared)
                     trimesh o compuesto
Difusor (base)       Plano estático       Normal: (0,1,0), Y=0.0
Cúpula superior      Semiesfera estática  Radio: 0.300m, centro Y=0.500m
Tubo de subción      Cylinder estático    Radio: 0.022m (levemente mayor
                     en eje Y            que bola), Y=0.45m–0.50m
```

### Materiales de colisión (Physics Materials)

| Par de superficies | Coeficiente restitución `e` | Fricción dinámica `μk` | Justificación |
|---|---|---|---|
| Bola ↔ Acrílico | `0.68` | `0.22` | Espuma poliuretano vs PMMA |
| Bola ↔ Bola | `0.65` | `0.35` | Espuma vs espuma |
| Bola ↔ Difusor metálico | `0.50` | `0.40` | Amortiguación en base |

---

## 5. Mecanismo de Detección de Subción

La extracción de la bola ganadora no es aleatoria: es **emergente**. La bola que primero cruza el umbral de entrada del tubo es la que se extrae.

```
Lógica de detección (evaluada cada tick):

  Para cada bola i:
    distancia_al_eje_tubo = √(x_i² + z_i²)
    en_rango_altura       = 0.44 < y_i < 0.50

    SI distancia_al_eje_tubo < radio_tubo (0.022m)
    Y  en_rango_altura == True
    Y  velocidad_y_i > 0  (bola viajando hacia arriba)
    ENTONCES: bola_capturada = i → extraída del mundo físico
```

Esta lógica garantiza que el resultado no es predeterminado: depende de qué bola llegue primero a esa zona, resultado directo de toda la historia de colisiones y fuerzas previas.

---

## 6. Topología de la Canalización de Producción

```
┌──────────────────────────────────────────────────────────────────┐
│  PROCESO PYTHON (proceso único, sin threading en el motor)       │
│                                                                  │
│  ┌─────────────────┐    ┌──────────────────┐                    │
│  │  Recolector de  │───▶│  Generador de    │                    │
│  │  entropía       │    │  condiciones     │                    │
│  │  (reloj + ASLR  │    │  iniciales       │                    │
│  │  + temp CPU)    │    │  (posiciones,    │                    │
│  └─────────────────┘    │  masas, offset   │                    │
│                         │  de campo)       │                    │
│                         └────────┬─────────┘                    │
│                                  │                              │
│                         ┌────────▼─────────┐                    │
│                         │  Motor Rapier.rs │                    │
│                         │  (via binding    │                    │
│                         │  rapier3d)       │                    │
│                         │                 │                    │
│                         │  Δt = 8.33ms    │                    │
│                         │  80 rigid bodies│                    │
│                         │  CCD activado   │                    │
│                         └────────┬─────────┘                    │
│                                  │                              │
│                         ┌────────▼─────────┐                    │
│                         │  Detector de     │                    │
│                         │  subción         │                    │
│                         │  (geometría      │                    │
│                         │  del tubo)       │                    │
│                         └────────┬─────────┘                    │
│                                  │ [bola_id, timestamp]         │
│                         ┌────────▼─────────┐                    │
│                         │  Vector de 20    │                    │
│                         │  resultados      │                    │
│                         │  (orden de       │                    │
│                         │  captura)        │                    │
│                         └────────┬─────────┘                    │
│                                  │                              │
│                         ┌────────▼─────────┐                    │
│                         │  Persistencia    │                    │
│                         │  PostgreSQL      │                    │
│                         │  (Ground Truth)  │                    │
│                         └──────────────────┘                    │
└──────────────────────────────────────────────────────────────────┘
```

---

## 7. Validación Estadística de la Aleatoriedad Emergente

El simulador no es válido por construcción: debe demostrarlo empíricamente.

### Pruebas de validación requeridas

| Prueba | Método | Umbral de aprobación |
|---|---|---|
| Frecuencia uniforme | Chi-cuadrado sobre distribución de los 80 números en 100,000 sorteos | p-value > 0.05 |
| Independencia serial | Correlación de Pearson entre sorteo N y sorteo N+1 | \|r\| < 0.01 |
| Análisis de intervalos | Gap Test: distancia entre reapariciones del mismo número | Distribución geométrica con p ≈ 20/80 |
| Ausencia de sesgo espacial | Verificar que ninguna posición del cilindro favorece un número | Mapa de calor de capturas uniforme |

### Señales de fallo en el diseño físico

Si las pruebas detectan sesgo, las causas son físicas, no algorítmicas:

```
Sesgo detectado              Causa probable
───────────────────────────  ────────────────────────────────────────
Ciertos números salen más    Campo de viento con asimetría espacial
                             → revisar F_vórtice y F_simplex

Correlación entre sorteos    Semilla de entropía insuficiente
consecutivos                 → añadir fuente adicional (temp CPU)

Bolas de masa alta salen     F_base_y insuficiente para masa máxima
menos                        → recalibrar magnitud del campo base

Primeras bolas siempre del   Posiciones iniciales con clustering
mismo sector                 → revisar dispersión de posición inicial
```

---

## 8. Checklist de Implementación

- [ ] Instalar `rapier3d` y verificar versión con soporte Speculative CCD
- [ ] Implementar recolector de entropía con las tres fuentes (reloj, ASLR, temperatura)
- [ ] Construir geometría del cilindro como collider compuesto (pared + base + cúpula)
- [ ] Implementar ruido Simplex 3D sin dependencias pesadas (formulación de Gustavson)
- [ ] Calibrar `F_base_y` para que el 95% de bolas se mantenga en suspensión a masa nominal
- [ ] Implementar detector de subción con las tres condiciones (eje, altura, velocidad Y)
- [ ] Ejecutar 10,000 sorteos headless y someter resultados al suite de pruebas estadísticas
- [ ] Ajustar parámetros físicos si alguna prueba falla antes de conectar a PostgreSQL

