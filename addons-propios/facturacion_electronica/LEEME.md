# Facturación electrónica (base)

Envía cada venta del POS como factura electrónica y cada devolución como nota crédito, **sin importar el proveedor**.
El proveedor se escoge en **Ajustes → Punto de venta → Facturación electrónica → Proveedor**. Con "Ninguno" el POS trabaja solo con tiquete.

## Módulos
| Módulo | Qué es |
| --- | --- |
| `facturacion_electronica` | La base: cola, reintentos sin internet, estados, pantalla de documentos, catálogos y vinculaciones. |
| `facturacion_siigo` | Proveedor Siigo Nube. |
| *(futuro)* `facturacion_alegra`, `facturacion_<otro>` | Un módulo pequeño por proveedor. |

Se instala solo el adaptador; la base entra sola como dependencia:
```powershell
.\venv\Scripts\python.exe odoo\odoo-bin -c odoo.conf -i facturacion_siigo --stop-after-init *> logs\fe.txt
```

## Configurar (igual para cualquier proveedor)
1. Ajustes → Punto de venta → Facturación electrónica: escoger el proveedor y escribir sus credenciales.
2. Dejar **Modo simulación** activo hasta tener credenciales reales.
3. **Probar conexión** y **Traer catálogos**.
4. Vincular: cada caja (pestaña *Facturación electrónica*: tipo de factura y de nota crédito), cada método de pago y el IVA 19% y 5%. El IVA 0% no hace falta.
5. Escoger vendedor, centro de costo y grupo de productos por defecto.
6. Revisar en **Punto de venta → Facturación electrónica → Documentos enviados**.

Si se cambia de proveedor, hay que traer los catálogos del nuevo y volver a vincular (las vinculaciones del anterior se ignoran).

## Cómo agregar un proveedor nuevo
1. Crear el módulo `facturacion_<clave>` con `depends: ['facturacion_electronica']`.
2. En `res.company`: `fe_provider = fields.Selection(selection_add=[('<clave>', 'Nombre')], ondelete={'<clave>': 'set default'})` y los campos de sus credenciales (más su bloque en Ajustes, antes de `//setting[@id='fe_actions']`).
3. Crear el modelo abstracto `fe.adapter.<clave>` con `_inherit = 'fe.adapter'` e implementar:
   - `_fe_test(company)` → mensaje.
   - `_fe_sync_catalogs(company)` → `{tipo: [{'external_id', 'name', 'code', 'percentage', 'active'}]}`.
   - `_fe_send(doc)` y `_fe_refresh(doc)` → `{'state', 'external_id', 'number', 'dian_status', 'cufe', 'errors', 'request', 'response'}`.
4. Para armar el documento, usar los datos ya preparados de `doc`: `_fe_date()`, `_fe_document_type()`, `_fe_customer()`, `_fe_lines()`, `_fe_payments()`, `_fe_original()`, `_fe_is_full_refund()`, `_fe_default(...)`.
5. Respetar `company.fe_simulation` y lanzar `FeConfigError` (falta configuración) o `FeError(retryable=...)` (red o rechazo).

`facturacion_siigo` sirve de ejemplo completo.
