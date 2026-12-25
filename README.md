# Tienda Pos

Punto de venta para cualquier tienda que mueva mercancía. Se instala en el computador de la tienda
y funciona sin internet. Las otras cajas del local se conectan a ese computador por la red.

- Ventas, cajas, cierres y cajeros con PIN.
- Inventario sincronizado con la tienda online (WooCommerce).
- Facturación electrónica por módulos (Siigo primero).
- Marca de cada negocio: logo, colores y fuente.
- Instalador de Windows de un clic y actualizaciones automáticas firmadas.

## Carpetas

| Carpeta | Qué hay |
|---|---|
| `addons-propios/` | Los módulos de Tienda Pos (ver su LEEME). |
| `instalador/` | Todo para armar el instalador de Windows y los paquetes de actualización. |
| `instalador/producto.json` | **Nombre, versión, colores e íconos del producto.** Para cambiar el nombre, se cambia aquí. |
| `instalador/scripts/` | Lo que corre en el PC de la tienda: revisar el equipo, instalar, crear la tienda, actualizar, desinstalar, conectar cajas. |
| `.github/workflows/` | Arma y publica el instalador cuando se crea una versión. |
| `scripts/desarrollo.ps1` | Arranca el ambiente de desarrollo en este PC. |

## Publicar una versión (las tiendas se actualizan solas)

1. Cambia `version` en `instalador/producto.json` (por ejemplo `1.0.1`).
2. Sube los cambios y crea la etiqueta:
   ```powershell
   git add .
   git commit -m "Versión 1.0.1"
   git tag v1.0.1
   git push origin main v1.0.1
   ```
3. GitHub arma el instalador y los paquetes, los firma y los publica en *Releases*.
4. Cada tienda revisa cada madrugada, al prender el equipo o con **Configuración → Buscar actualizaciones**: saca una copia, actualiza, revisa que todo abra y, si algo falla, vuelve a como estaba.

Requisito (una sola vez): el secreto `TP_LLAVE_PRIVADA` en *Settings → Secrets and variables → Actions*,
con el contenido de `claves/llave_privada.pem`. **Esa llave nunca se sube al repositorio.**

## Armar el instalador en este PC

```powershell
cd instalador
python construir.py
```
La primera vez baja solo lo que falta (unos minutos). El resultado queda en `instalador/salida/`.
Necesita Python 3.12, git y NSIS.

## Licencias

Tienda Pos usa componentes de código abierto. Sus avisos de licencia están en `instalador/LICENCIAS.txt`
y se incluyen en cada instalación.
