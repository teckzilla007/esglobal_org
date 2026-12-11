"""Sections 12 and 14: the figures the two management views read.

Ageing, SLA status, escalation and days-to-renewal are stored so the lists can
filter, group and colour on them. They are refreshed by a daily job (the
specification asks for a daily refresh) and whenever a record's stage, owner
or escalation flag changes.
"""
from odoo import _, api, fields, models

RAG = [('green', 'Green'), ('amber', 'Amber'), ('red', 'Red')]
SLA = [('on_track', 'On Track'), ('at_risk', 'At Risk'), ('breached', 'Breached')]


class ResCompany(models.Model):
    _inherit = 'res.company'

    esgs_ageing_amber_days = fields.Integer(string='Ageing: Amber From (days)', default=7)
    esgs_ageing_red_days = fields.Integer(string='Ageing: Red After (days)', default=14)
    esgs_sla_risk_days = fields.Integer(
        string='No Contact: At Risk After (days)', default=3,
        help='Days since the last logged communication before a record is At Risk.')
    esgs_sla_breach_days = fields.Integer(string='No Contact: Breached After (days)', default=7)


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    esgs_last_communication_date = fields.Date(string='Last Communication', readonly=True, copy=False)
    esgs_days_in_stage = fields.Integer(string='Days in Stage', readonly=True, copy=False, aggregator='avg')
    esgs_ageing_band = fields.Selection(RAG, string='Ageing', readonly=True, copy=False)
    esgs_sla_status = fields.Selection(SLA, string='SLA Status', readonly=True, copy=False)
    esgs_escalation_manual = fields.Boolean(string='Escalate', tracking=True, copy=False)
    esgs_escalated = fields.Boolean(string='Escalation Flag', readonly=True, copy=False)
    esgs_latest_quote_state = fields.Char(string='Quotation Status', compute='_compute_esgs_latest_quote_state')

    def _compute_esgs_latest_quote_state(self):
        labels = dict(self.env['sale.order']._fields['state']._description_selection(self.env))
        for lead in self:
            orders = lead.order_ids.sorted(lambda o: o.id, reverse=True)
            lead.esgs_latest_quote_state = labels.get(orders[0].state, orders[0].state) if orders else False

    def _esgs_refresh_pipeline_health(self):
        if not self:
            return
        today = fields.Date.context_today(self)
        Message = self.env['mail.message'].sudo()
        Activity = self.env['mail.activity'].sudo().with_context(active_test=False)
        last = {}
        for group in Message._read_group(
                [('model', '=', 'crm.lead'), ('res_id', 'in', self.ids),
                 ('message_type', 'in', ('comment', 'email'))],
                ['res_id'], ['date:max']):
            last[group[0]] = group[1] and group[1].date()
        if 'date_done' in Activity._fields:
            for group in Activity._read_group(
                    [('res_model', '=', 'crm.lead'), ('res_id', 'in', self.ids), ('date_done', '!=', False)],
                    ['res_id'], ['date_done:max']):
                done = group[1]
                if done and (not last.get(group[0]) or done > last[group[0]]):
                    last[group[0]] = done
        for lead in self:
            company = lead.company_id or self.env.company
            entered = lead.date_last_stage_update or lead.create_date
            days = (today - entered.date()).days if entered else 0
            closed = lead.probability >= 100 or not lead.active or lead.esgs_opp_status in ('won', 'lost', 'cancelled') \
                or lead.esgs_lead_status in ('disqualified', 'converted') and lead.type == 'lead'
            band = sla = False
            if not closed:
                band = 'red' if days > company.esgs_ageing_red_days else \
                    'amber' if days >= company.esgs_ageing_amber_days else 'green'
                contact = last.get(lead.id) or (lead.create_date and lead.create_date.date())
                quiet = (today - contact).days if contact else 0
                sla = 'breached' if quiet > company.esgs_sla_breach_days else \
                    'at_risk' if quiet > company.esgs_sla_risk_days else 'on_track'
            vals = {
                'esgs_last_communication_date': last.get(lead.id) or False,
                'esgs_days_in_stage': days,
                'esgs_ageing_band': band,
                'esgs_sla_status': sla,
                'esgs_escalated': bool(not closed and (lead.esgs_escalation_manual or band == 'red' or sla == 'breached')),
            }
            if any(lead[name] != value for name, value in vals.items()):
                super(CrmLead, lead).write(vals)

    def write(self, vals):
        res = super().write(vals)
        if {'stage_id', 'esgs_escalation_manual', 'esgs_opp_status', 'esgs_lead_status', 'active'} & set(vals):
            self.filtered(lambda l: (l.company_id or self.env.company).esgs_crm_enabled)._esgs_refresh_pipeline_health()
        return res

    @api.model
    def _cron_esgs_pipeline_health(self):
        companies = self.env['res.company'].sudo().search([('esgs_crm_enabled', '=', True)])
        if companies:
            self.sudo().search([('company_id', 'in', companies.ids)])._esgs_refresh_pipeline_health()
        self.env['res.partner'].sudo()._esgs_refresh_account_health()

    def action_esgs_toggle_escalation(self):
        for lead in self:
            lead.esgs_escalation_manual = not lead.esgs_escalation_manual
        return True


class ResPartner(models.Model):
    _inherit = 'res.partner'

    esgs_contract_state = fields.Char(string='Contract Status', readonly=True, copy=False)
    esgs_days_to_renewal = fields.Integer(string='Days to Renewal', readonly=True, copy=False)
    esgs_renewal_rag = fields.Selection(RAG, string='Renewal', readonly=True, copy=False)
    esgs_escalation_manual = fields.Boolean(string='Escalate Account', tracking=True)
    esgs_open_expansion_count = fields.Integer(
        string='Open Cross-sell Opportunities', compute='_compute_esgs_open_expansion_count')
    esgs_turnover_flag = fields.Boolean(string='Contact Turnover', compute='_compute_esgs_turnover_flag')
    esgs_review_overdue = fields.Boolean(string='Review Overdue', compute='_compute_esgs_turnover_flag')

    def _compute_esgs_open_expansion_count(self):
        Lead = self.env['crm.lead']
        for partner in self:
            partner.esgs_open_expansion_count = Lead.search_count([
                ('partner_id', 'child_of', partner.id), ('type', '=', 'opportunity'),
                ('esgs_opp_type', '=', 'expansion'), ('esgs_opp_status', '=', 'open')]) if partner.id else 0

    @api.depends('esgs_contact_turnover_notes', 'esgs_next_review_date')
    def _compute_esgs_turnover_flag(self):
        today = fields.Date.context_today(self)
        for partner in self:
            partner.esgs_turnover_flag = bool((partner.esgs_contact_turnover_notes or '').strip())
            partner.esgs_review_overdue = bool(partner.esgs_next_review_date and partner.esgs_next_review_date < today)

    @api.model
    def _esgs_refresh_account_health(self):
        """Contract status and days to renewal per account: Green >90d, Amber 30-90d, Red <30d."""
        today = fields.Date.context_today(self)
        Contract = self.env['esgs.contract'].sudo()
        labels = dict(Contract._fields['state']._description_selection(self.env))
        accounts = Contract.search([]).mapped('partner_id') | self.search([('esgs_renewal_rag', '!=', False)])
        for account in accounts:
            live = Contract.search([('partner_id', '=', account.id), ('state', 'in', ('signed', 'active'))])
            dated = live.filtered('end_date').sorted('end_date')
            vals = {'esgs_contract_state': False, 'esgs_days_to_renewal': 0, 'esgs_renewal_rag': False}
            if live:
                vals['esgs_contract_state'] = labels.get(live[0].state)
            else:
                latest = Contract.search([('partner_id', '=', account.id)], order='id desc', limit=1)
                vals['esgs_contract_state'] = labels.get(latest.state) if latest else False
            if dated:
                days = (dated[0].end_date - today).days
                vals['esgs_days_to_renewal'] = days
                vals['esgs_renewal_rag'] = 'green' if days > 90 else 'amber' if days >= 30 else 'red'
            if any(account[name] != value for name, value in vals.items()):
                account.write(vals)
        return True
