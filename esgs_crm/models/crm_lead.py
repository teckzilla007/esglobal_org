from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

LEAD_STATUS = [
    ('new', 'New'), ('contacted', 'Contacted'), ('nurture', 'Nurture'),
    ('qualified', 'Qualified'), ('disqualified', 'Disqualified'), ('converted', 'Converted'),
]
# Section 5.3 default probabilities for the lead statuses.
LEAD_STATUS_PROBABILITY = {'new': 5, 'contacted': 10, 'nurture': 10, 'qualified': 20, 'disqualified': 0}
LEAD_TYPE = [
    ('new_business', 'New Business'), ('existing_new_port', 'Existing Customer - New Port'),
    ('existing_new_service', 'Existing Customer - New Service'), ('tender', 'Tender'),
]
COMPANY_TYPE = [
    ('shipowner', 'Shipowner'), ('ship_manager', 'Ship Manager'), ('operator', 'Operator'),
    ('charterer', 'Charterer'), ('trader', 'Trader'), ('offshore', 'Offshore'),
    ('cruise', 'Cruise'), ('government', 'Government'), ('other', 'Other'),
]
REGION = [('apac', 'APAC'), ('emea', 'EMEA'), ('americas', 'Americas'), ('middle_east', 'Middle East')]
SEGMENT = [('strategic', 'Strategic'), ('key', 'Key'), ('standard', 'Standard'), ('occasional', 'Occasional')]
DEPARTMENT = [
    ('operations', 'Operations'), ('chartering', 'Chartering'), ('technical', 'Technical'),
    ('commercial', 'Commercial'), ('procurement', 'Procurement'),
]
DECISION_ROLE = [
    ('decision_maker', 'Decision Maker'), ('influencer', 'Influencer'),
    ('gatekeeper', 'Gatekeeper'), ('user', 'User'),
]
CHANNEL = [('email', 'Email'), ('phone', 'Phone'), ('whatsapp', 'WhatsApp'), ('in_person', 'In-person')]
REASON_FOR_CHANGE = [
    ('service_issues', 'Service Issues'), ('pricing', 'Pricing'),
    ('new_relationship', 'New Relationship'), ('network_coverage', 'Network Coverage'),
    ('other', 'Other'),
]
REVENUE_FREQUENCY = [('per_call', 'Per Call'), ('monthly', 'Monthly'), ('annual', 'Annual'), ('one_off', 'One-off')]
CONTRACT_DURATION = [
    ('6m', '6 Months'), ('1y', '1 Year'), ('2y', '2 Years'), ('3y', '3+ Years'), ('spot', 'Spot'),
]
QUALIFICATION = [('pending', 'Pending'), ('qualified', 'Qualified'), ('disqualified', 'Disqualified')]
OPP_STATUS = [
    ('open', 'Open'), ('won', 'Won'), ('lost', 'Lost'), ('on_hold', 'On Hold'), ('cancelled', 'Cancelled'),
]
OPP_TYPE = [
    ('new_business', 'New Business'), ('expansion', 'Existing Customer Expansion'),
    ('renewal', 'Renewal'), ('tender', 'Tender'),
]
TENDER_TYPE = [('open', 'Open'), ('restricted', 'Restricted'), ('invited', 'Invited'), ('framework', 'Framework')]
TENDER_RESULT = [('pending', 'Pending'), ('shortlisted', 'Shortlisted'), ('won', 'Won'), ('lost', 'Lost')]
WINLOSS_REASON = [
    ('price', 'Price'), ('service_quality', 'Service Quality'), ('relationship', 'Relationship'),
    ('network_coverage', 'Network Coverage'), ('timing', 'Timing'), ('no_decision', 'No Decision'),
    ('other', 'Other'),
]


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    esgs_crm_enabled = fields.Boolean(related='company_id.esgs_crm_enabled')

    # ---- 4.1 Lead identification ------------------------------------------
    esgs_lead_ref = fields.Char(string='Lead ID', readonly=True, copy=False, index=True)
    esgs_lead_date = fields.Date(string='Date Raised', default=fields.Date.context_today, copy=False)
    esgs_lead_status = fields.Selection(
        LEAD_STATUS, string='Lead Status', default='new', tracking=True, copy=False,
        help='Position of the enquiry before it becomes an opportunity (section 5.3).')
    esgs_next_followup_date = fields.Date(
        string='Next Follow-up', tracking=True, copy=False,
        help='When to re-engage a Nurture lead. Required while the status is Nurture.')
    esgs_lead_type = fields.Selection(LEAD_TYPE, string='Lead Type', tracking=True)

    # ---- 4.2 Company / principal ------------------------------------------
    esgs_company_type = fields.Selection(COMPANY_TYPE, string='Company Type')
    esgs_region = fields.Selection(REGION, string='Region')
    esgs_hq_location = fields.Char(string='HQ Location')
    esgs_parent_company = fields.Char(string='Parent Company')
    esgs_existing_customer = fields.Boolean(
        string='Existing Customer?', help='The company already has an active account.')
    esgs_prior_relationship = fields.Boolean(
        string='Prior Relationship?', help='A past (lapsed) agency relationship exists.')
    esgs_segment = fields.Selection(SEGMENT, string='Segment')

    # ---- 4.3 Contact -------------------------------------------------------
    esgs_contact_department = fields.Selection(DEPARTMENT, string='Department')
    esgs_decision_role = fields.Selection(DECISION_ROLE, string='Decision Role')
    esgs_preferred_channel = fields.Selection(CHANNEL, string='Preferred Channel', default='email')

    # ---- 4.4 Requirement ---------------------------------------------------
    esgs_port_line_ids = fields.One2many('esgs.opportunity.port', 'lead_id', string='Ports', copy=True)
    esgs_vessel_line_ids = fields.One2many('esgs.opportunity.vessel', 'lead_id', string='Vessels', copy=True)
    esgs_trade_route = fields.Char(string='Trade / Route')
    esgs_calls_total = fields.Integer(string='Calls (Total Est.)')
    esgs_calls_per_month = fields.Float(string='Calls / Month')
    esgs_current_agent = fields.Char(string='Current Agent')
    esgs_reason_for_change = fields.Selection(REASON_FOR_CHANGE, string='Reason for Change')
    esgs_contract_required = fields.Boolean(string='Contract Required?')
    esgs_tender_required = fields.Boolean(string='Tender Required?')

    # ---- 4.5 / 6.2 Commercial ---------------------------------------------
    esgs_revenue_frequency = fields.Selection(REVENUE_FREQUENCY, string='Revenue Frequency')
    esgs_contract_duration = fields.Selection(CONTRACT_DURATION, string='Contract Duration')
    esgs_annual_value = fields.Monetary(string='Annual Value', currency_field='company_currency', tracking=True)
    esgs_margin_percent = fields.Float(string='Est. Margin %')
    esgs_weighted_value = fields.Monetary(
        string='Weighted Value', currency_field='company_currency',
        compute='_compute_esgs_weighted_value', store=True,
        help='Annual Value x Probability.')
    esgs_primary_port_id = fields.Many2one('esg.port', string='Primary Port', tracking=True)
    esgs_competitors = fields.Char(string='Competing Agents')
    esgs_decision_criteria = fields.Text(string='Decision Criteria')
    esgs_decision_date = fields.Date(string='Decision Date')
    esgs_budget_confirmed = fields.Boolean(string='Budget Confirmed?')

    # ---- 5.1 Qualification -------------------------------------------------
    esgs_qualification_status = fields.Selection(
        QUALIFICATION, string='Qualification Status', default='pending', tracking=True, copy=False)
    esgs_qualification_date = fields.Date(string='Qualification Date', readonly=True, copy=False)
    esgs_qualified_by_id = fields.Many2one('res.users', string='Qualified By', readonly=True, copy=False)
    esgs_qualification_notes = fields.Text(string='Qualification Notes')
    esgs_disqualification_reason_id = fields.Many2one(
        'esgs.disqualification.reason', string='Disqualification Reason', tracking=True, copy=False)
    esgs_disqualification_note = fields.Char(string='Disqualification Detail', copy=False)

    # ---- 6.1 Opportunity identification -----------------------------------
    esgs_opp_ref = fields.Char(string='Opportunity ID', readonly=True, copy=False, index=True)
    esgs_opp_status = fields.Selection(OPP_STATUS, string='Opportunity Status', default='open', tracking=True, copy=False)
    esgs_opp_type = fields.Selection(OPP_TYPE, string='Opportunity Type', tracking=True)

    # ---- 6.3 Stakeholders --------------------------------------------------
    esgs_primary_contact_id = fields.Many2one('res.partner', string='Primary Contact')
    esgs_decision_maker_id = fields.Many2one('res.partner', string='Decision Maker (Contact)')
    esgs_influencer_ids = fields.Many2many(
        'res.partner', 'esgs_lead_influencer_rel', 'lead_id', 'partner_id', string='Influencers')
    esgs_sponsor_id = fields.Many2one('res.users', string='Internal Sponsor')

    # ---- 6.4 Tender / RFQ --------------------------------------------------
    esgs_tender_ref = fields.Char(string='Tender Ref.')
    esgs_tender_type = fields.Selection(TENDER_TYPE, string='Tender Type')
    esgs_tender_submission_date = fields.Date(string='Tender Submission Date')
    esgs_tender_result = fields.Selection(TENDER_RESULT, string='Tender Result')

    # ---- 6.5 Outcome -------------------------------------------------------
    esgs_winloss_reason = fields.Selection(WINLOSS_REASON, string='Win / Loss Reason', tracking=True, copy=False)
    esgs_actual_close_date = fields.Date(string='Actual Close Date', copy=False)
    esgs_next_steps = fields.Text(string='Next Steps')

    # ---- 10 / 11 -----------------------------------------------------------
    esgs_contract_ids = fields.One2many('esgs.contract', 'lead_id', string='Contracts')
    esgs_contract_count = fields.Integer(compute='_compute_esgs_contract_count')

    @api.depends('esgs_annual_value', 'probability')
    def _compute_esgs_weighted_value(self):
        for lead in self:
            lead.esgs_weighted_value = (lead.esgs_annual_value or 0.0) * (lead.probability or 0.0) / 100.0

    def _compute_esgs_contract_count(self):
        for lead in self:
            lead.esgs_contract_count = len(lead.esgs_contract_ids)

    # ---- numbering ---------------------------------------------------------
    def _esgs_assign_refs(self):
        Sequence = self.env['ir.sequence'].sudo()
        for lead in self:
            if not (lead.company_id or self.env.company).esgs_crm_enabled:
                continue
            vals = {}
            if not lead.esgs_lead_ref and lead.type == 'lead':
                vals['esgs_lead_ref'] = Sequence.next_by_code('esgs.lead')
            if not lead.esgs_opp_ref and lead.type == 'opportunity':
                vals['esgs_opp_ref'] = Sequence.next_by_code('esgs.opportunity')
                if lead.esgs_lead_ref and lead.esgs_lead_status != 'converted':
                    vals['esgs_lead_status'] = 'converted'
            if vals:
                super(CrmLead, lead).write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        leads._esgs_assign_refs()
        return leads

    def write(self, vals):
        res = super().write(vals)
        if vals.get('type') == 'opportunity' or 'company_id' in vals:
            self._esgs_assign_refs()
        return res

    # ---- rules -------------------------------------------------------------
    @api.constrains('esgs_lead_status', 'esgs_next_followup_date')
    def _check_esgs_nurture_followup(self):
        for lead in self:
            if lead.esgs_lead_status == 'nurture' and not lead.esgs_next_followup_date:
                raise ValidationError(_('Set the Next Follow-up date for a Nurture lead.'))

    @api.constrains('esgs_qualification_status', 'esgs_disqualification_reason_id', 'esgs_disqualification_note')
    def _check_esgs_disqualification(self):
        for lead in self:
            if lead.esgs_qualification_status != 'disqualified':
                continue
            reason = lead.esgs_disqualification_reason_id
            if not reason:
                raise ValidationError(_('Choose a Disqualification Reason.'))
            if reason.requires_note and not (lead.esgs_disqualification_note or '').strip():
                raise ValidationError(_('Explain the reason: "%s" needs a short description.', reason.name))

    @api.constrains('esgs_opp_type', 'esgs_tender_ref')
    def _check_esgs_tender_ref(self):
        for lead in self:
            if lead.type == 'opportunity' and lead.esgs_opp_type == 'tender' and not lead.esgs_tender_ref:
                raise ValidationError(_('A Tender opportunity needs its Tender Ref.'))

    @api.constrains('esgs_opp_status', 'esgs_winloss_reason', 'esgs_actual_close_date')
    def _check_esgs_outcome(self):
        for lead in self:
            if lead.esgs_opp_status in ('won', 'lost') and lead.esgs_crm_enabled:
                if not lead.esgs_winloss_reason:
                    raise ValidationError(_('Record the Win / Loss Reason before closing the opportunity.'))
                if not lead.esgs_actual_close_date:
                    raise ValidationError(_('Record the Actual Close Date before closing the opportunity.'))

    @api.onchange('esgs_lead_status')
    def _onchange_esgs_lead_status(self):
        if self.type == 'lead' and self.esgs_lead_status in LEAD_STATUS_PROBABILITY:
            self.probability = LEAD_STATUS_PROBABILITY[self.esgs_lead_status]

    @api.onchange('esgs_opp_status')
    def _onchange_esgs_opp_status(self):
        if self.esgs_opp_status in ('won', 'lost') and not self.esgs_actual_close_date:
            self.esgs_actual_close_date = fields.Date.context_today(self)

    # ---- actions -----------------------------------------------------------
    def action_esgs_qualify(self):
        for lead in self:
            if not lead.partner_id and not lead.partner_name:
                raise UserError(_('An identifiable customer is required before a lead can be qualified.'))
            lead.write({
                'esgs_qualification_status': 'qualified',
                'esgs_qualification_date': fields.Date.context_today(lead),
                'esgs_qualified_by_id': self.env.uid,
                'esgs_lead_status': 'qualified' if lead.type == 'lead' else lead.esgs_lead_status,
                'esgs_disqualification_reason_id': False,
                'esgs_disqualification_note': False,
            })
        return True

    def action_esgs_disqualify(self):
        for lead in self:
            if not lead.esgs_disqualification_reason_id:
                raise UserError(_('Choose a Disqualification Reason first.'))
            lead.write({
                'esgs_qualification_status': 'disqualified',
                'esgs_qualification_date': fields.Date.context_today(lead),
                'esgs_qualified_by_id': self.env.uid,
                'esgs_lead_status': 'disqualified' if lead.type == 'lead' else lead.esgs_lead_status,
            })
        return True

    def action_esgs_open_contracts(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Contracts / Agency Appointments'),
            'res_model': 'esgs.contract', 'view_mode': 'list,form',
            'domain': [('lead_id', '=', self.id)],
            'context': {'default_lead_id': self.id, 'default_partner_id': self.partner_id.commercial_partner_id.id,
                        'default_annual_value': self.esgs_annual_value},
        }
