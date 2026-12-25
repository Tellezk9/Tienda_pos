from . import models


def _aplicar_nombre(env):
    env['ir.config_parameter']._marca_producto_aplicar()
