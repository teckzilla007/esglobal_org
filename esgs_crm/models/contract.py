from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EsgsContract(models.Model):
    """Section 10: created when an opportunity is won."""
    _name = 'esgs.contract'
    _description = 'Contract / Agency Appointment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start_date desc, id desc'

    name = fields.Char(string='Contract ID', readonly=True, copy=False, default='New')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    lead_id = fields.Many2one(
        'crm.lead', string='Related Opportunity', domain=[('type', '=', 'opportunity')],
        ondelete='restrict', tracking=True)
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True)
    user_id = fields.Many2one('res.users', string='Owner', default=lambda self: self.env.user, tracking=True)
    contract_type = fields.Selection(
        [('general_agency', 'General Agency Agreement'), ('protective_agency', 'Protective Agency'),
         ('husbandry', 'Husbandry'), ('framework', 'Framework'), ('spot_order', 'Spot Order')],
        required=True, tracking=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('under_review', 'Under Review'), ('signed', 'Signed'),
         ('active', 'Active'), ('expired', 'Expired'), ('terminated', 'Terminated')],
        string='Contract Status', default='draft', required=True, tracking=True)
    start_date = fields.Date(required=True, tracking=True)
    end_date = fields.Date(tracking=True)
    signed_by_customer_id = fields.Many2one('res.partner', string='Signed By (Customer)')
    signed_by_user_id = fields.Many2one('res.users', string='Signed By (Company)')
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
    annual_value = fields.Monetary(
        string='Contract Value (Annualised)', currency_field='currency_id',
        groups='sales_team.group_sale_salesman,esgs_crm.group_esgs_finance,esgs_crm.group_esgs_management')
    attachment_ids = fields.Many2many(
        'ir.attachment', 'esgs_contract_attachment_rel', 'contract_id', 'attachment_id',
        string='Signed Contract Document')
    renewal_reminder_date = fields.Date(
        compute='_compute_renewal_reminder_date', store=True, readonly=False,
        help='A reminder activity is raised for the owner on this date. '
             'Defaults to six months before the end date.')
    renewal_reminder_sent = fields.Boolean(readonly=True, copy=False)
    days_to_renewal = fields.Integer(compute='_compute_days_to_renewal')
    onboarding_ids = fields.One2many('esgs.onboarding', 'contract_id', string='Onboarding')
    onboarding_count = fields.Integer(compute='_compute_onboarding_count')
    active = fields.Boolean(default=True)

    @api.depends('end_date')
    def _compute_renewal_reminder_date(self):
        for contract in self:
            if contract.end_date and not contract.renewal_reminder_date:
                contract.renewal_reminder_date = contract.end_date - relativedelta(months=6)

    @api.depends('end_date')
    def _compute_days_to_renewal(self):
        today = fields.Date.context_today(self)
        for contract in self:
            contract.days_to_renewal = (contract.end_date - today).days if contract.end_date else 0

    def _compute_onboarding_count(self):
        for contract in self:
            contract.onboarding_count = len(contract.onboarding_ids)

    @api.constrains('start_date', 'end_date')
    def _check_dates(self):
        for contract in self:
            if contract.end_date and contract.start_date and contract.end_date < contract.start_date:
                raise ValidationError(_('The contract cannot end before it starts.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('esgs.contract') or 'New'
        return super().create(vals_list)

    def action_start_onboarding(self):
        self.ensure_one()
        onboarding = self.onboarding_ids[:1] or self.env['esgs.onboarding'].create({
            'contract_id': self.id, 'lead_id': self.lead_id.id, 'partner_id': self.partner_id.id,
            'company_id': self.company_id.id,
            'commercial_owner_id': (self.lead_id.user_id or self.user_id or self.env.user).id,
        })
        return {'type': 'ir.actions.act_window', 'res_model': 'esgs.onboarding',
                'res_id': onboarding.id, 'view_mode': 'form'}

    def action_open_onboarding(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Customer Onboarding'),
                'res_model': 'esgs.onboarding', 'view_mode': 'list,form',
                'domain': [('contract_id', '=', self.id)], 'context': {'default_contract_id': self.id}}

    @api.model
    def _cron_renewal_and_expiry(self):
        today = fields.Date.context_today(self)
        due = self.search([
            ('renewal_reminder_date', '<=', today), ('renewal_reminder_sent', '=', False),
            ('state', 'in', ('signed', 'active'))])
        for contract in due:
            contract.activity_schedule(
                'mail.mail_activity_data_todo', date_deadline=today,
                summary=_('Contract renewal: %s', contract.name),
                note=_('%(contract)s for %(customer)s ends on %(end)s. Start the renewal discussion.',
                       contract=contract.name, customer=contract.partner_id.display_name,
                       end=contract.end_date or _('no fixed date')),
                user_id=(contract.user_id or self.env.user).id)
            contract.renewal_reminder_sent = True
        self.search([('end_date', '<', today), ('state', 'in', ('signed', 'active'))]).write({'state': 'expired'})
