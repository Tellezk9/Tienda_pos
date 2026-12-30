from odoo import models
from odoo.tools import config


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _get_report_url(self, layout=None):
        # El PDF se arma en este mismo computador: que lea estilos e imágenes por la dirección
        # interna y no por la que haya quedado guardada (nombre del equipo, IP de otra caja...).
        if self.env['ir.config_parameter'].sudo().get_param('report.url'):
            return super()._get_report_url(layout=layout)
        return 'http://127.0.0.1:%s' % (config.get('http_port') or 8069)
