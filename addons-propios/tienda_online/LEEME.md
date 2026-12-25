# Tienda online (base)

Conecta el POS con una tienda online que ya existe, **sin importar la plataforma**.

- El POS manda en el inventario: el stock disponible de la bodega elegida se publica en la tienda (cada 5 minutos y apenas se mueve un producto).
- Los productos se emparejan por **SKU = referencia interna** (también variantes).
- Los pedidos pagados en la tienda descuentan inventario; si se cancelan o reembolsan, el stock vuelve.
- Opcional: publicar precios con IVA incluido.

## Módulos
| Módulo | Qué es |
| --- | --- |
| `tienda_online` | La base: emparejamiento por SKU, publicación de stock y precio, pedidos y devoluciones de inventario. |
| `tienda_woocommerce` | Plataforma WooCommerce (WordPress). |
| *(futuro)* `tienda_shopify` | Un módulo pequeño por plataforma. |

```powershell
.\venv\Scripts\python.exe odoo\odoo-bin -c odoo.conf -i tienda_woocommerce --stop-after-init *> logs\tienda.txt
```

## Configurar WooCommerce
1. En WordPress: WooCommerce → Ajustes → Avanzado → API REST → Añadir clave, permisos **Lectura/Escritura**.
2. Punto de venta → Tienda online → Tiendas → Nuevo: plataforma WooCommerce, URL (https://…), clave, secreto y bodega.
3. **Probar conexión** → **Vincular productos por SKU** → **Sincronizar ahora**. Desde ahí sigue solo.

Pedidos con productos que no están en el POS quedan en *Requiere atención*; se crea o corrige el producto y se pulsa *Reintentar*.

## Cómo agregar una plataforma nueva
1. Módulo `tienda_<clave>` con `depends: ['tienda_online']`.
2. En `shop.store`: `provider = fields.Selection(selection_add=[('<clave>', 'Nombre')], ondelete={'<clave>': 'cascade'})` y sus credenciales (vista: dentro de `//group[@name='connection']`).
3. Modelo abstracto `shop.adapter.<clave>` con `_inherit = 'shop.adapter'` e implementar `_shop_test`, `_shop_list_products`, `_shop_push` y `_shop_fetch_orders` (formatos descritos en `models/shop_adapter.py`).

`tienda_woocommerce` sirve de ejemplo completo.
