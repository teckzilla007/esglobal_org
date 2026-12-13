from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    esgs_named_client = fields.Boolean(
        string='Named Client',
        help='Port calls for this customer follow the Named Client route: the PIC and the '
             'category come from this flag, not from the port.')
