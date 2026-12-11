from odoo import _, api, fields, models
from odoo.exceptions import UserError


class EsgsOnboarding(models.Model):
    """Section 11: handover from Commercial to Operations before go-live."""
    _name = 'esgs.onboarding'
    _description = 'Customer Onboarding'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Onboarding ID', readonly=True, copy=False, default='New')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    contract_id = fields.Many2one('esgs.contract', string='Related Contract', ondelete='restrict', tracking=True)
    lead_id = fields.Many2one('crm.lead', string='Related Opportunity', ondelete='restrict')
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True)
    state = fields.Selection(
        [('not_started', 'Not Started'), ('in_progress', 'In Progress'),
         ('completed', 'Completed'), ('on_hold', 'On Hold')],
        string='Onboarding Status', default='not_started', required=True, tracking=True)
    ops_account_setup = fields.Boolean(
        string='Operational Account Setup', tracking=True,
        help='Customer created in the agency operations system.')
    finance_setup = fields.Boolean(
        string='Credit / Finance Setup', tracking=True,
        help='Credit terms and billing set up in the finance system.')
    sop_captured = fields.Boolean(string='Standard Operating Instructions Captured', tracking=True)
    sop_attachment_ids = fields.Many2many(
        'ir.attachment', 'esgs_onboarding_sop_rel', 'onboarding_id', 'attachment_id', string='SOP Document')
    ops_contact_ids = fields.Many2many(
        'res.partner', 'esgs_onboarding_ops_contact_rel', 'onboarding_id', 'partner_id',
        string='Nominated Operational Contacts')
    port_network_confirmed = fields.Boolean(string='Port Network Confirmation', tracking=True)
    go_live_date = fields.Date(string='Go-Live Date', tracking=True)
    commercial_owner_id = fields.Many2one(
        'res.users', string='Handover Owner (Commercial)', required=True,
        default=lambda self: self.env.user, tracking=True)
    operations_owner_id = fields.Many2one('res.users', string='Handover Owner (Operations)', tracking=True)
    notes = fields.Text(string='Onboarding Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('esgs.onboarding') or 'New'
        return super().create(vals_list)

    def action_start(self):
        self.write({'state': 'in_progress'})

    def action_hold(self):
        self.write({'state': 'on_hold'})

    def action_complete(self):
        for onboarding in self:
            missing = []
            if not onboarding.ops_account_setup:
                missing.append(_('Operational Account Setup'))
            if not onboarding.finance_setup:
                missing.append(_('Credit / Finance Setup'))
            if not onboarding.operations_owner_id:
                missing.append(_('Handover Owner (Operations)'))
            if missing:
                raise UserError(_('Complete these before closing the onboarding: %s', ', '.join(missing)))
            onboarding.write({
                'state': 'completed',
                'go_live_date': onboarding.go_live_date or fields.Date.context_today(onboarding),
            })
            # Carry the handover onto the account's operational profile (section 13).
            account = onboarding.partner_id.commercial_partner_id
            vals = {'esgs_account_status': 'active'}
            if onboarding.ops_contact_ids:
                vals['esgs_ops_contact_ids'] = [fields.Command.link(c.id) for c in onboarding.ops_contact_ids]
            if onboarding.sop_attachment_ids:
                vals['esgs_sop_attachment_ids'] = [fields.Command.link(a.id) for a in onboarding.sop_attachment_ids]
            if onboarding.notes and not account.esgs_special_handling:
                vals['esgs_special_handling'] = onboarding.notes
            if not account.esgs_account_manager_id:
                vals['esgs_account_manager_id'] = onboarding.commercial_owner_id.id
            account.write(vals)
            if onboarding.contract_id.state == 'signed':
                onboarding.contract_id.state = 'active'
        return True
