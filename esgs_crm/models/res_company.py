from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    esgs_crm_enabled = fields.Boolean(
        string='Shipping CRM Specification',
        help='Show the lead status, qualification, stakeholder, tender and outcome '
             'sections of the ES Global Shipping CRM specification on this '
             "company's leads and opportunities.")
