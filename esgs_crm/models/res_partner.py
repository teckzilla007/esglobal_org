from odoo import api, fields, models

from .crm_lead import CHANNEL, COMPANY_TYPE, DECISION_ROLE, DEPARTMENT, REGION, SEGMENT


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # ---- 4.2 / 4.3: company and contact classification ---------------------
    esgs_company_type = fields.Selection(COMPANY_TYPE, string='Principal Type')
    esgs_region = fields.Selection(REGION, string='Region')
    esgs_parent_company = fields.Char(string='Ultimate Parent')
    esgs_contact_department = fields.Selection(DEPARTMENT, string='Functional Department')
    esgs_decision_role = fields.Selection(DECISION_ROLE, string='Decision Role')
    esgs_preferred_channel = fields.Selection(CHANNEL, string='Preferred Channel')
    esgs_contact_status = fields.Selection(
        [('active', 'Active'), ('inactive', 'Inactive'), ('left', 'Left Company')],
        string='Contact Status', default='active')

    # ---- 13: account operational profile -----------------------------------
    esgs_account_tier = fields.Selection(SEGMENT, string='Account Tier / Segment', tracking=True)
    esgs_account_manager_id = fields.Many2one('res.users', string='Account Manager', tracking=True)
    esgs_account_status = fields.Selection(
        [('active', 'Active'), ('at_risk', 'At Risk'), ('dormant', 'Dormant'), ('churned', 'Churned')],
        string='Account Status', tracking=True)
    esgs_active_service_ids = fields.Many2many(
        'esg.crm.service.type', 'esgs_partner_service_type_rel', 'partner_id', 'service_type_id',
        string='Active Services', help='Services actually in use, not just contracted.')
    esgs_port_ids = fields.Many2many(
        'esg.port', 'esgs_partner_port_rel', 'partner_id', 'port_id', string='Ports Served (Actual)')
    esgs_contract_ids = fields.One2many('esgs.contract', 'partner_id', string='Contracts')
    esgs_renewal_review_date = fields.Date(string='Renewal / Next Review Date')
    esgs_billing_contact_id = fields.Many2one('res.partner', string='Billing Contact')
    esgs_ops_contact_ids = fields.Many2many(
        'res.partner', 'esgs_partner_ops_contact_rel', 'partner_id', 'contact_id', string='Operational Contact(s)')
    esgs_escalation_contact_id = fields.Many2one('res.partner', string='Escalation Contact')
    esgs_sop_attachment_ids = fields.Many2many(
        'ir.attachment', 'esgs_partner_sop_rel', 'partner_id', 'attachment_id',
        string='Standard Operating Instructions')
    esgs_special_handling = fields.Text(string='Special Handling Notes')
    esgs_vessel_ids = fields.Many2many(
        'esg.job.anchor', 'esgs_partner_vessel_rel', 'partner_id', 'anchor_id',
        string='Vessels Typically Calling', domain=[('kind', '=', 'vessel')])
    esgs_health = fields.Selection(
        [('green', 'Green'), ('amber', 'Amber'), ('red', 'Red')], string='Account Health Score',
        tracking=True,
        help='Set by the Account Manager for now. The calculated score needs SLA and '
             'revenue feeds from operations and finance.')
    esgs_last_contact_date = fields.Date(
        string='Last Contact Date', compute='_compute_esgs_last_contact_date',
        help='Most recent completed activity or logged message on this account.')
    esgs_last_review_date = fields.Date(string='Last Review / QBR Date')
    esgs_next_review_date = fields.Date(string='Next Scheduled Review Date')
    esgs_contact_turnover_notes = fields.Text(string='Key Contact Turnover Notes')
    esgs_competitor_present = fields.Boolean(string='Competitor Present')
    esgs_competitor_notes = fields.Char(string='Competitor Detail')
    esgs_cross_sell = fields.Text(string='Open Cross-sell Potential')

    def _compute_esgs_last_contact_date(self):
        Message = self.env['mail.message'].sudo()
        for partner in self:
            last = False
            if partner.id:
                message = Message.search([
                    ('model', '=', 'res.partner'), ('res_id', '=', partner.id),
                    ('message_type', 'in', ('comment', 'email'))], order='date desc', limit=1)
                last = message.date and message.date.date()
            partner.esgs_last_contact_date = last
