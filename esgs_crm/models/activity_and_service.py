from odoo import fields, models


class MailActivity(models.Model):
    """Section 8: the commercial detail a call, meeting or email carries."""
    _inherit = 'mail.activity'

    esgs_direction = fields.Selection(
        [('inbound', 'Inbound'), ('outbound', 'Outbound'), ('internal', 'Internal')], string='Direction')
    esgs_no_response = fields.Boolean(
        string='No Response', help='The customer did not answer or reply.')
    esgs_next_action = fields.Char(string='Next Action')
    esgs_next_action_date = fields.Date(string='Next Action Due')


class ServiceRequirement(models.Model):
    """Section 7.1: scope and pricing basis per service on the deal."""
    _inherit = 'esg.crm.service.requirement'

    esgs_scope_notes = fields.Char(string='Scope Notes', help='Specific inclusions / exclusions for this service.')
    esgs_pricing_basis = fields.Selection(
        [('per_call', 'Per Call'), ('retainer', 'Monthly Retainer'),
         ('per_transaction', 'Per Transaction'), ('lump_sum', 'Lump Sum')], string='Pricing Basis')
