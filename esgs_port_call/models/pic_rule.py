from odoo import fields, models


class EsgsPortCallPicRule(models.Model):
    """Stage 1: who is the person in charge of a new port call.

    Rules are read in sequence; the first that matches wins. The process map
    gives: Special Project or Named Client -> one PIC; otherwise by port.
    """
    _name = 'esgs.port.call.pic.rule'
    _description = 'Port Call PIC Assignment Rule'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    applies_to = fields.Selection(
        [('special', 'Special Project or Named Client'), ('port', 'By Port'), ('default', 'Everything Else')],
        required=True, default='port')
    port_ids = fields.Many2many('esg.port', string='Ports')
    user_id = fields.Many2one('res.users', string='PIC', required=True)
    active = fields.Boolean(default=True)
