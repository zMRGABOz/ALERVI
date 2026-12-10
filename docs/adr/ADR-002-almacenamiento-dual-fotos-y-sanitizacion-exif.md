# ADR-002: Almacenamiento dual de fotografías y sanitización obligatoria de metadatos EXIF

- **Fecha:** 2026-11-14
- **Estado:** Aceptado
- **Iteración / Referencia:** Commits `0f32c86` (`feat(fotos): sanitizar EXIF de fotografias y guardarlas en supabase`), `8c18047` (`fix(backend): corregir bugs en endpoints de fotos`)
- **Restricciones asociadas:** Normativa de protección de datos personales (Ley 19.628 / Ley 21.719), despliegue reproducible en entornos locales y CI sin dependencias cloud obligatorias.

## Contexto y disparador

Las fichas de inspección en terreno permiten a los inspectores municipales adjuntar fotografías JPEG/PNG (máx. 5 MB). Durante la implementación del módulo de evidencias surgieron dos riesgos concretos:

1. **Privacidad:** las fotografías capturadas con teléfonos móviles suelen contener metadatos EXIF (coordenadas GPS exactas del inspector, modelo de dispositivo y marca temporal) que no deben exponerse ni almacenarse.
2. **Reproducibilidad y pruebas:** acoplar el backend exclusivamente a Supabase Storage impedía ejecutar pruebas automatizadas en CI y despliegues locales aislados sin credenciales externas.

## Alternativas consideradas

1. **Almacenar fotografías como `BYTEA` en PostgreSQL:** simplifica respaldos en una sola base de datos, pero infla el tamaño de la BD relacional, encarece copias de seguridad y degrada el rendimiento de consultas espaciales.
2. **Dependencia exclusiva de Supabase Storage:** adecuado para producción, pero rompe la ejecutabilidad local offline y exige secretos cloud en cada ejecución de pruebas.
3. **Backend de almacenamiento dual configurable (`PHOTO_STORAGE_BACKEND`) + sanitización EXIF en el servidor:** permite alternar entre sistema de archivos local (POSIX) y Supabase Storage (HTTPS REST), eliminando siempre los metadatos EXIF antes de persistir.

## Decisión

Se implementó una capa de abstracción de almacenamiento en `packages/backend-api/app/services/storage_service.py` gobernada por la variable `PHOTO_STORAGE_BACKEND` (`local` / `supabase`), con:

- Validación estricta de formato (JPEG/PNG) y tamaño máximo (5 MB).
- Re-codificación/sanitización obligatoria para remover todos los metadatos EXIF antes de escribir el archivo en disco local o enviarlo a Supabase Storage.

## Trade-off asumido

> **Se sacrificó** la simplicidad de mantener un único adaptador de almacenamiento y la conservación de metadatos EXIF originales de la cámara **para obtener** cumplimiento estricto de privacidad de los inspectores y despliegues/CI 100 % reproducibles sin dependencias cloud obligatorias, **por la restricción** legal de protección de datos personales y la restricción de despliegue reproducible en entornos diferenciados.

## Efecto verificado con evidencia

- Sanitización EXIF y selección de backend implementadas en `packages/backend-api/app/services/storage_service.py`.
- Pruebas automatizadas de carga, validación y recuperación de fotografías ejecutadas en la suite de backend (`packages/backend-api/tests/test_endpoints.py` y `packages/backend-api/tests/test_services.py`) en CI sin requerir conexión a Supabase Storage.
- Entornos local (`docker-compose.yml`) y producción diferenciados únicamente mediante configuración (`PHOTO_STORAGE_BACKEND`).
