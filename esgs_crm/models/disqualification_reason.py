from odoo import fields, models


class EsgsDisqualificationReason(models.Model):
    _name = 'esgs.disqualification.reason'
    _description = 'Lead Disqualification Reason'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    requires_note = fields.Boolean(
        string='Explanation Required',
        help='"Other": the user must say why in free text.')
    active = fields.Boolean(default=True)
