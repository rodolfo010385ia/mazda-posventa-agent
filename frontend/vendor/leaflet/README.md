# Leaflet 1.9.4 (copia local)

- Origen: paquete oficial `leaflet@1.9.4` del registro npm (`https://registry.npmjs.org/leaflet/-/leaflet-1.9.4.tgz`).
- Integridad del paquete verificada el 2026-12-02: `sha512-nxS1ynzJOmOlHp+iL3FyWqK89GtNL8U8rvlMOsQdTTssxZwCXh8N2NB3GDQOL+YR3XnWyZAxwQixURb+FA74PA==`.
- Archivos copiados sin modificar: `dist/leaflet.js`, `dist/leaflet.css`, `dist/images/*.png` y `LICENSE` (BSD-2-Clause).
- Motivo: la CSP del portal (`script-src 'self'; style-src 'self'`) bloquea el CDN; alojar la librería evita cargar código de terceros en el navegador. Ver `docs/DECISIONES_TECNICAS.md`.
- Para actualizar: descargar la nueva versión del registro npm, verificar su `dist.integrity` y reemplazar estos archivos.
