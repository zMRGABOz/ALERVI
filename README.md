# ALERVI

```
   ___ _    ___ ___  _   _ ___
  /   | |  | __| _ \| | / /_ _|
 / /| | |_ | _||   /| |/ / | |
/_/ |_|___|___|_|\_\|___/ |___|
 Alerta y Evaluacion de Riesgo Vial
```

> Sistema de priorizacion vial y alerta temprana para la gestion municipal
> y prevencion ciudadana de siniestros viales.

[![CI Backend](https://github.com/zMRGABOz/ALERVI/actions/workflows/ci-backend.yml/badge.svg?branch=main)](https://github.com/zMRGABOz/ALERVI/actions/workflows/ci-backend.yml)
[![CI Web](https://github.com/zMRGABOz/ALERVI/actions/workflows/ci-web.yml/badge.svg?branch=main)](https://github.com/zMRGABOz/ALERVI/actions/workflows/ci-web.yml)
[![CI Mobile](https://github.com/zMRGABOz/ALERVI/actions/workflows/ci-mobile.yml/badge.svg?branch=main)](https://github.com/zMRGABOz/ALERVI/actions/workflows/ci-mobile.yml)
[![Demo Web](https://img.shields.io/badge/Demo%20Web-Vercel-0f172a?logo=vercel)](https://alervi-web-municipal.vercel.app/)

---

## <*> Descripcion

ALERVI es una plataforma geoespacial con doble proposito:

1. **Modulo Municipal (DSS):** Dashboard web que clasifica, jerarquiza y explica
   la criticidad de intersecciones viales mediante un Indice de Prioridad (0-100),
   con fichas de inspeccion de terreno.

2. **Modulo Ciudadano:** App Android que visualiza zonas de alto riesgo y genera
   alertas de proximidad para conductores.

**Zona piloto:** Comuna de Concepción (código 08101), Chile.

---

## [=] Vista General y Demostracion

### App Movil Ciudadana (Android · Kotlin / Jetpack Compose / MapLibre Native)

<table>
  <tr>
    <td align="center" width="33%">
      <img src="./docs/assets/mobile_demo_alerta.gif" width="245" alt="Demostracion de alertas de proximidad en Av. Los Carrera" />
      <br />
      <sub><strong>Alertas en conduccion:</strong> disparo por corredor direccional, atenuacion de advertidos (RB-14) y rechazo de calles paralelas.</sub>
    </td>
    <td align="center" width="33%">
      <img src="./docs/assets/mobile_mapa_corredor.png" width="245" alt="Mapa ciudadano en MapLibre Native con filtros Critico y Alto" />
      <br />
      <sub><strong>Mapa ciudadano Local-First:</strong> 2.671 puntos CONASET con filtros acumulativos por severidad y escalado dinamico.</sub>
    </td>
    <td align="center" width="33%">
      <img src="./docs/assets/mobile_configuracion.png" width="245" alt="Pantalla de configuracion pre-viaje y privacidad" />
      <br />
      <sub><strong>Configuracion pre-viaje:</strong> umbral de severidad, atenuacion de puntos ya advertidos y control del servicio.</sub>
    </td>
  </tr>
</table>

- **Arquitectura Local-First e indexacion espacial:** catalogo semilla offline de 2.671 puntos, sincronizacion en segundo plano con *backoff* y grilla UTM 18S (celdas de 250 m) para evaluacion local en tiempo constante respecto al catalogo total.
- **Corredor direccional y privacidad estricta (Ley 21.719):** calculo de trayectoria y rumbo sobre terreno exclusivamente en RAM, sin persistencia ni registro en logs de coordenadas GPS ([ADR-005](./docs/adr/ADR-005-arquitectura-local-first-y-corredor-alertas-android.md)).
- **Documentacion tecnica, GIF de filtros y guia de compilacion:** ver [apps/mobile-ciudadano/README.md](./apps/mobile-ciudadano/README.md).

### Plataforma Web Municipal (Next.js 16 · FastAPI · PostGIS)

<table>
  <tr>
    <td align="center" width="50%">
      <img src="./docs/assets/web_mapa_publico.png" width="440" alt="Mapa publico de puntos criticos de Concepcion en la web" />
      <br />
      <sub><strong>Mapa publico (/mapa):</strong> explorador cartografico en MapLibre GL + CARTO Positron con detalle por interseccion.</sub>
    </td>
    <td align="center" width="50%">
      <img src="./docs/assets/web_panel_municipal.png" width="440" alt="Panel municipal con Top 10 de intersecciones prioritarias" />
      <br />
      <sub><strong>Panel municipal (/resumen):</strong> priorizacion multicriterio explicable (IP 0-100) y acceso al ranking comunal.</sub>
    </td>
  </tr>
</table>

---

## {#} Arquitectura

```
+------------------+     +------------------+
|  API CONASET     |     |  Contexto OSM    |
|  (Siniestros)    |     |  (Colegios, etc) |
+--------+---------+     +--------+---------+
         '------------+------------'
                       v
    +--------------------------------------+
    |   Backend FastAPI + PostGIS          |
    |   Motor de Scoring Espacial          |
    +------------------+-------------------+
                       |
          +------------+------------+
          v                         v
 +-------------------+  +--------------------+
 |  Web Municipal    |  |  App Android       |
 |  (Next.js)        |  |  (Kotlin / Compose)|
 +-------------------+  +--------------------+
```

---

## {%} Stack Tecnologico

| Componente | Tecnologia |
|-----------|-----------|
| Backend | Python 3.12 + FastAPI |
| Base de Datos | PostgreSQL 16 + PostGIS 3.4 |
| Frontend Web | Next.js 16 + React 19 + TypeScript + MapLibre GL JS |
| App Movil | Kotlin 2.0 + Jetpack Compose + MapLibre Native |
| Contenedores | Docker + Docker Compose (4 servicios) |
| CI/CD | GitHub Actions (4 workflows) |
| Tests E2E | Playwright (Chromium, Firefox, WebKit) |

---

## {>} Guia de Setup Rapido

Esta seccion documenta el proceso paso a paso para levantar el entorno de desarrollo local.
Toda la infraestructura (Base de Datos + API) esta paquetizada en contenedores para garantizar que todo el equipo trabaje en igualdad de condiciones.

### 1. Pre-requisitos del Sistema

Asegurate de tener instalado lo siguiente antes de comenzar:
- **Git** >= 2.30
- **Docker Desktop** (o Docker Engine + Docker Compose Plugin) funcionando y corriendo.
- **Python** >= 3.12 (Solo si deseas ejecutar el backend fuera de Docker)
- **Node.js** >= 22 LTS (Para el frontend municipal fuera de Docker)
- **Android Studio** + JDK 17 (Para compilar la App Kotlin)

### 2. Clonar e Inicializar

```bash
# Clonar el repositorio
git clone https://github.com/zMRGABOz/ALERVI.git
cd ALERVI

# Configurar variables de entorno locales
# (El archivo .env es ignorado por Git por seguridad)
cp .env.example .env
```

### 3. Levantar Infraestructura con Docker

Los 4 servicios (`db` con PostgreSQL 16 + PostGIS 3.4, `datos-dev` para carga inicial idempotente, `backend` con FastAPI y `web` con Next.js) arrancan con un solo comando:

```bash
# Construir e iniciar todos los servicios esperando los healthchecks
docker compose up -d --build --wait

# Verificar estado de los contenedores (datos-dev termina en Exited 0; db, backend y web en healthy)
docker compose ps -a
```

### 4. Verificar Servicios

Una vez que los contenedores esten listos, verifica que todo este sano:

- **Plataforma Web Municipal (Mapa Publico):** Abre en tu navegador [http://localhost:3000/mapa](http://localhost:3000/mapa)
- **Documentacion API (Swagger):** Abre en tu navegador [http://localhost:8000/docs](http://localhost:8000/docs)
- **Health Check API:** Ejecuta `curl -s http://localhost:8000/health` (Deberia retornar `{"status":"ok",...}`)
- **Base de Datos:** Accesible en `localhost:5432` según `POSTGRES_PORT` definido en `.env` (`5433` como fallback si no existe `.env`; puerto `5432` dentro de Docker).

#### Autenticación y Credenciales de Desarrollo
La API implementa autenticación mediante **Bearer Token (JWT HS256)**:
- `POST /api/v1/auth/login`: Valida correo y contraseña (y código MFA TOTP de 6 dígitos para el Administrador). Devuelve un access token Bearer.
- **Cuentas de prueba (Seed):**
  | Rol | Correo | Contraseña | MFA (desarrollo) |
  | :--- | :--- | :--- | :--- |
  | Administrador | `admin@alervi.test` | `Dev-2026-ALERVI` | `482910` (`ADMIN_MFA_DEFAULT_CODE` en `.env.example`) |
  | Inspector | `inspector@alervi.test` | `Dev-2026-ALERVI` | No requiere |
- **Rutas protegidas (`Authorization: Bearer <token>`):**
  - **Requieren rol `administrador`:** `/api/v1/usuarios` (CRUD) y `/api/v1/auditoria`.
  - **Requieren usuario autenticado:** `/api/v1/inspections` (creación y actualización de fichas, subida de fotografías).

#### Reglas Clave de la API
- **Ranking Jerarquizado (`/api/v1/ranking`):** Soporta tanto `anio` individual (ej. `?anio=2024`) como rango (`periodo_inicio` y `periodo_fin`). La ordenación se realiza globalmente por Índice de Prioridad (IP) y desempates multicriterio según la regla **RB-7**.
- **Fichas de Inspección (`/api/v1/inspections`):** La `fecha_visita` debe ser una fecha no futura (`<= HOY`, formato `YYYY-MM-DD`, regla **RB-10**).
- **Privacidad y Telemetría (`/api/v1/alerts`):** Jamás se persisten ni registran coordenadas GPS sin procesar en logs técnicos (**RNF-S-8**).

### 5. Acceso en la Nube (Vercel + Render + Supabase)

La rama `main` despliega automáticamente el sistema en entornos cloud gratuitos:

- **Plataforma Web Municipal (Vercel):** [https://alervi-web-municipal.vercel.app/](https://alervi-web-municipal.vercel.app/)
- **Backend API (Render):** [https://alervi.onrender.com/health](https://alervi.onrender.com/health) (Swagger en `/docs`)
- **Base de Datos y Storage:** PostgreSQL 16 + PostGIS 3.4 y bucket `fichas` en Supabase.

> **Nota sobre arranque en frío:** En el plan gratuito de Render, si el servicio estuvo inactivo fuera de la franja monitoreada (`06:00–22:00` mediante `cron-job.org`), la primera solicitud puede demorar ~27 s mientras despierta el contenedor.

### 6. Compilar e Instalar la App Móvil Android

Requiere **JDK 17 completo** (`JAVA_HOME` con `javac`) y **Android SDK (API 35)**; compatible con Android 9.0 (API 28) o superior.

```bash
cd apps/mobile-ciudadano

# 1. Compilar APK sin backend ni red (flavor mock, semilla local de 2.671 puntos)
./gradlew :app:assembleMockDebug

# 2. Compilar APK conectado al backend Docker local (http://10.0.2.2:8000)
./gradlew :app:assembleLocalDebug

# 3. Instalar vía ADB en emulador o teléfono conectado
adb install -r app/build/outputs/apk/mock/debug/app-mock-debug.apk
```

También es posible copiar el archivo `.apk` generado (`app/build/outputs/apk/<flavor>/debug/`) al teléfono habilitando instalación desde orígenes desconocidos, o abrir `apps/mobile-ciudadano` en Android Studio. Para pruebas instrumentadas, cobertura JaCoCo y simulación de ruta GPS ver [apps/mobile-ciudadano/README.md](./apps/mobile-ciudadano/README.md).

### 7. Comandos Utiles de Operacion

```bash
# Ver logs del backend en tiempo real
docker compose logs -f backend

# Detener los servicios sin borrar datos
docker compose down

# Detener los servicios Y BORRAR la base de datos (Reset total)
docker compose down -v
```

### 8. Calidad de Codigo y Pruebas

#### Pre-commit hooks
Antes de hacer commits, instala los hooks locales:

```bash
pip install pre-commit
pre-commit install
```

#### Backend API (Linter, Formateo y Tests)
El backend cuenta con validación estricta de estilo y pruebas automatizadas (cobertura requerida $\ge 80\%$):

```bash
cd packages/backend-api

# 1. Linter estático (Ruff)
ruff check .

# 2. Formateador de código
ruff format .

# 3. Verificar formateo sin modificar (verificación de CI)
ruff format --check .

# 4. Ejecutar suite de pruebas con reporte de cobertura
pytest tests/ -v --cov=app --cov-report=term-missing
```

---

## {+} Estructura del Proyecto

```
alervi/
|
|-- .github/
|   |-- workflows/
|   |   |-- ci-backend.yml            # Lint (Ruff) + Test (pytest >= 80%) en cada PR
|   |   |-- ci-web.yml                # Lint (ESLint) + tsc + Test (Jest >= 80%) + Build
|   |   |-- ci-mobile.yml             # Build Kotlin + Lint + JUnit/JaCoCo + Emulador API 34
|   |   '-- ci-e2e.yml                # Playwright E2E cross-browser (mock + stack real Docker)
|   '-- PULL_REQUEST_TEMPLATE/
|       '-- pull_request_template.md  # Plantilla obligatoria de PRs
|
|-- apps/
|   |-- web-municipal/                # ---- Frontend Web (Next.js 16 + React 19 + TS) ----
|   |   |-- src/
|   |   |   |-- app/                  # App Router (/mapa, /login, /primer-acceso, /resumen, /ranking, /terreno, /ponderaciones, /inspectores)
|   |   |   |-- components/           # Map (MapLibre GL JS), Ranking, PointDetail, FichaTerreno, Inspectores, Weights, Auth, Filters, UI
|   |   |   |-- config/               # Configuracion de entorno y mapa base CARTO
|   |   |   |-- hooks/                # Custom hooks React
|   |   |   |-- services/             # Cliente API REST y adaptadores
|   |   |   |-- types/                # Tipos TS generados desde OpenAPI 3.1
|   |   |   '-- __tests__/            # Suites unitarias Jest (>= 80% lineas y ramas)
|   |   '-- Dockerfile
|   |
|   '-- mobile-ciudadano/             # ---- App Android (Kotlin 2.0 + Compose + MapLibre Native) ----
|       |-- app/src/
|       |   |-- main/java/cl/alervi/
|       |   |   |-- ui/               # Pantallas (Mapa, Alerta, Onboarding, Ajustes) y componentes Compose
|       |   |   |-- data/             # Retrofit, cache local-first y repositorios
|       |   |   |-- domain/           # Modelos, grilla UTM 18S (Kruger), corredor lateral y casos de uso
|       |   |   |-- location/         # ForegroundService (FusedLocationProvider) y alertas sonoras
|       |   |   '-- di/               # Inyeccion de dependencias (Hilt)
|       |   |-- main/res/             # Recursos Android y cadenas legales
|       |   |-- test/                 # Tests unitarios JUnit + benchmark local-first
|       |   '-- androidTest/          # Tests instrumentados Compose/Hilt (API 34)
|       |-- scripts/                  # Ruta GPX reproducible de Concepcion
|       '-- gradle/                   # Catalogo de versiones (libs.versions.toml)
|
|-- packages/
|   |-- backend-api/                  # ---- Backend (Python 3.12 + FastAPI) ----
|   |   |-- app/
|   |   |   |-- main.py               # Entry point FastAPI, rutas y middleware de observabilidad
|   |   |   |-- models/               # Modelos SQLAlchemy 2.0 + GeoAlchemy2
|   |   |   |-- schemas/              # Schemas Pydantic v2
|   |   |   |-- services/             # Scoring espacial/OLS/Monte Carlo, CRUD, storage dual sin EXIF
|   |   |   |-- core/                 # Config, BD, seguridad (JWT HS256, version_sesion, MFA TOTP, Argon2id)
|   |   |   '-- utils/                # Helpers
|   |   |-- tests/                    # pytest (unit, integracion, seguridad, carga Locust)
|   |   '-- Dockerfile
|   |
|   |-- db/                           # ---- Base de Datos (PostgreSQL 16 + PostGIS 3.4) ----
|   |   |-- migrations/               # Migraciones SQL 001 a 005 (esquema, roles, RLS, inspectores)
|   |   |-- ingest/                   # Cargadores idempotentes CONASET/OSM y GeoJSON de Concepcion
|   |   |-- seeds/                    # Datos base de desarrollo
|   |   |-- scripts/                  # Respaldo y simulacro de recuperacion (backup_restore.sh)
|   |   '-- README.md
|   |
|   '-- shared-contracts/             # ---- Contrato (fuente de verdad) ----
|       |-- openapi.yaml              # Especificacion OpenAPI 3.1.0
|       '-- types/                    # Artefactos de tipado compartido
|
|-- docs/                             # ---- Documentacion tecnica respaldada ----
|   |-- adr/                          # Architecture Decision Records (ADR-001 a ADR-005)
|   |-- assets/                       # Capturas y GIFs demostrativos para los READMEs
|   |-- diagramas/                    # Diagramas C4 (niveles 1 a 3)
|   '-- validaciones/                 # Pauta, entrevistas ENT-01..03 y auditoria WCAG 2.1
|
|-- e2e/                              # ---- Tests End-to-End y Accesibilidad ----
|   |-- tests/                        # Specs de Playwright (cross-browser)
|   |-- scripts/                      # Auditoria automatizada WCAG (wcag_audit.mjs)
|   '-- playwright.config.ts
|
|-- docker-compose.yml                # 4 servicios: db + datos-dev + backend + web
|-- .env.example                      # Variables de entorno (plantilla)
|-- .gitignore
|-- CONTRIBUTING.md                   # /!\ LEER ANTES DE CONTRIBUIR
'-- README.md                         # <-- Estas aqui
```

---

## {::} Equipo

| Rol | Responsabilidad |
|-----|----------------|
| Jefe de Proyecto | Gestion + Frontend Web |
| Lider Tecnico | Arquitectura + Backend |
| Lider de Calidad | QA + Tests |
| Lider de Datos y Seguridad | Scoring + BD |
| Lider de Operacion | DevOps + App Movil |

---

## // Convenciones

**Lee [CONTRIBUTING.md](./CONTRIBUTING.md) antes de contribuir.** Define:

- Convencion de commits (Conventional Commits)
- Convencion de ramas (Git Flow)
- Plantilla de Pull Requests
- Politica de revision de codigo

---

## (-) Licencia

Este proyecto es desarrollado como parte de la asignatura Proyecto Informatico,
Ingenieria Civil Informatica. Todos los derechos reservados al equipo de desarrollo.
