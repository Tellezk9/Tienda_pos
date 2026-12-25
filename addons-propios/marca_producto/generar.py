"""Genera los archivos de marca del producto a partir de producto.json.

Uso:  python generar.py
Cambia el nombre, las iniciales o el color en producto.json y vuelve a correr este archivo
(el instalador lo hace solo al compilar). Si pones tu propio icono en static/img/icono_propio.png,
se usa ese en vez de las iniciales.
"""
import json
import os
from xml.sax.saxutils import escape

AQUI = os.path.dirname(os.path.abspath(__file__))


def leer():
    with open(os.path.join(AQUI, 'producto.json'), encoding='utf-8') as f:
        p = json.load(f)
    p.setdefault('nombre', 'Tienda Pos')
    p.setdefault('iniciales', ''.join(w[0] for w in p['nombre'].split()[:2]).upper())
    p.setdefault('color', '#2E7D6B')
    p.setdefault('color_texto', '#FFFFFF')
    return p


def escribir(ruta, texto):
    ruta = os.path.join(AQUI, ruta)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, 'w', encoding='utf-8', newline='\n') as f:
        f.write(texto)


def icono(p):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print('Pillow no está instalado: se deja el icono que exista.')
        return
    propio = os.path.join(AQUI, 'static', 'img', 'icono_propio.png')
    if os.path.exists(propio):
        img = Image.open(propio).convert('RGBA').resize((512, 512))
    else:
        img = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, 511, 511), radius=110, fill=p['color'])
        fuente = None
        for cand in ('DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 'arialbd.ttf'):
            try:
                fuente = ImageFont.truetype(cand, 230)
                break
            except OSError:
                continue
        fuente = fuente or ImageFont.load_default()
        texto = p['iniciales'][:3]
        caja = d.textbbox((0, 0), texto, font=fuente)
        w, h = caja[2] - caja[0], caja[3] - caja[1]
        d.text(((512 - w) / 2 - caja[0], (512 - h) / 2 - caja[1]), texto, font=fuente, fill=p['color_texto'])
    img.save(os.path.join(AQUI, 'static', 'img', 'icono.png'))
    img.resize((256, 256)).save(os.path.join(AQUI, 'static', 'description', 'icon.png'))
    img.save(os.path.join(AQUI, 'static', 'img', 'icono.ico'), sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def generar():
    p = leer()
    n = escape(p['nombre'])
    escribir('static/src/producto_datos.js',
             '/** Generado por generar.py desde producto.json. No editar a mano. */\n'
             'export const PRODUCTO = %s;\n' % json.dumps({k: p[k] for k in ('nombre', 'iniciales', 'color')}, ensure_ascii=False))

    escribir('static/src/pos_textos.xml', f'''<?xml version="1.0" encoding="UTF-8"?>
<!-- Generado por generar.py desde producto.json. No editar a mano. -->
<templates xml:space="preserve">
    <t t-name="marca_producto.OrderReceipt" t-inherit="point_of_sale.OrderReceipt" t-inherit-mode="extension">
        <xpath expr="//div[hasclass('footer-powered-by')]/span" position="replace">
            <span>{n}</span>
        </xpath>
    </t>
    <t t-name="marca_producto.OdooLogo" t-inherit="point_of_sale.OdooLogo" t-inherit-mode="extension">
        <xpath expr="//svg" position="replace">
            <span class="fw-bold text-nowrap" style="font-size: 0.85em;">{n}</span>
        </xpath>
    </t>
</templates>
''')

    escribir('views/marca_producto_views.xml', f'''<?xml version="1.0" encoding="utf-8"?>
<!-- Generado por generar.py desde producto.json. No editar a mano. -->
<odoo>
    <!-- Pestaña del navegador e ícono -->
    <template id="layout" inherit_id="web.layout" name="Producto: título e ícono">
        <xpath expr="//title" position="replace">
            <title t-esc="title or '{n}'"/>
        </xpath>
        <xpath expr="//link[@rel='shortcut icon']" position="replace">
            <link type="image/png" rel="shortcut icon" t-att-href="x_icon or '/marca_producto/static/img/icono.png'"/>
        </xpath>
    </template>

    <!-- Inicio de sesión: sin la marca del motor ni enlace a bases de datos -->
    <template id="login_layout" inherit_id="web.login_layout" name="Producto: inicio de sesión">
        <xpath expr="//div[@t-if='not disable_footer']" position="replace">
            <div class="text-center small mt-4 pt-3 border-top text-muted" t-if="not disable_footer">{n}</div>
        </xpath>
    </template>

    <!-- "Powered by" de portal y otras páginas -->
    <template id="brand_promotion_message" inherit_id="web.brand_promotion_message" name="Producto: promoción">
        <xpath expr="//t[@t-set='odoo_logo']" position="replace"/>
        <xpath expr="//t[@t-set='final_message']" position="replace"/>
        <xpath expr="//t[@t-out]" position="replace">
            <span>{n}</span><t t-if="_message" t-out="' - ' + _message"/>
        </xpath>
    </template>

    <!-- Página sin conexión -->
    <template id="webclient_offline" inherit_id="web.webclient_offline" name="Producto: sin conexión">
        <xpath expr="//img" position="replace">
            <img src="/marca_producto/static/img/icono.png" alt="{n}" style="width: 96px;"/>
        </xpath>
        <xpath expr="//p" position="replace">
            <p>Revisa la conexión y vuelve a intentarlo. {n} cargará apenas vuelvas a estar en línea.</p>
        </xpath>
    </template>

    <!-- Pie de los correos -->
    <template id="mail_layout" inherit_id="mail.mail_notification_layout" name="Producto: correos">
        <xpath expr="//a[contains(@href, 'utm_medium=email')]" position="replace">
            <span>{n}</span>
        </xpath>
    </template>
    <template id="mail_light" inherit_id="mail.mail_notification_light" name="Producto: correos simples">
        <xpath expr="//a[contains(@href, 'utm_medium=email')]" position="replace">
            <span>{n}</span>
        </xpath>
    </template>
</odoo>
''')
    icono(p)
    print('Marca generada para: %s' % p['nombre'])


if __name__ == '__main__':
    generar()
