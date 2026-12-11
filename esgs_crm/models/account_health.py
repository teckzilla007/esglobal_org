"""Section 14 rows that Odoo itself can feed, and the calculated health score.

Revenue and invoices come from posted customer invoices in this database, call
volume from the job register. SLA compliance and margin still need the agency
operations system and are not calculated here.
"""
from datetime import date

from odoo import _, api, fields, models

from .pipeline_health import RAG


class EsgsAccountIncident(models.Model):
    _name = 'esgs.account.incident'
    _description = 'Account Complaint / Incident'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'state, date_opened, id'

    name = fields.Char(string='Subject', required=True, tracking=True)
    partner_id = fields.Many2one('res.partner', string='Account', required=True, index=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    kind = fields.Selection([('complaint', 'Complaint'), ('incident', 'Incident')], required=True, default='complaint')
    user_id = fields.Many2one('res.users', string='Owner', default=lambda self: self.env.user, tracking=True)
    date_opened = fields.Date(required=True, default=fields.Date.context_today)
    date_resolved = fields.Date(readonly=True, copy=False)
    state = fields.Selection([('open', 'Open'), ('resolved', 'Resolved')], default='open', required=True, tracking=True)
    description = fields.Text()
    resolution = fields.Text()
    age_days = fields.Integer(string='Days Open', compute='_compute_age_days')

    @api.depends('date_opened', 'date_resolved', 'state')
    def _compute_age_days(self):
        today = fields.Date.context_today(self)
        for incident in self:
            end = incident.date_resolved if incident.state == 'resolved' and incident.date_resolved else today
            incident.age_days = (end - incident.date_opened).days if incident.date_opened else 0

    def action_resolve(self):
        self.write({'state': 'resolved', 'date_resolved': fields.Date.context_today(self)})

    def action_reopen(self):
        self.write({'state': 'open', 'date_resolved': False})


class ResPartner(models.Model):
    _inherit = 'res.partner'

    esgs_incident_ids = fields.One2many('esgs.account.incident', 'partner_id', string='Complaints / Incidents')
    esgs_open_incident_count = fields.Integer(string='Open Complaints / Incidents', readonly=True, copy=False)
    esgs_oldest_incident_days = fields.Integer(string='Oldest Open (days)', readonly=True, copy=False)
    esgs_revenue_ytd = fields.Monetary(
        string='Revenue YTD', currency_field='currency_id', readonly=True, copy=False,
        help='Posted customer invoices less credit notes this calendar year, before tax.')
    esgs_revenue_target = fields.Monetary(
        string='Annual Target', currency_field='currency_id', readonly=True, copy=False,
        help='Annualised value of the signed and active contracts.')
    esgs_revenue_variance = fields.Float(
        string='Revenue vs Target %', readonly=True, copy=False,
        help='Revenue YTD against the target pro-rated to today.')
    esgs_outstanding_amount = fields.Monetary(string='Outstanding Invoices', currency_field='currency_id', readonly=True, copy=False)
    esgs_overdue_amount = fields.Monetary(string='Overdue Invoices', currency_field='currency_id', readonly=True, copy=False)
    esgs_calls_forecast = fields.Integer(string='Calls / Year (Forecast)', help='Call volume sold, per year.')
    esgs_jobs_ytd = fields.Integer(string='Jobs YTD', readonly=True, copy=False, help='Jobs opened for this customer this calendar year.')
    esgs_calls_variance = fields.Float(string='Calls vs Forecast %', readonly=True, copy=False)
    esgs_health_calc = fields.Selection(
        RAG, string='Health (Calculated)', readonly=True, copy=False,
        help='Red: account At Risk or Churned, renewal under 30 days, a complaint open more than '
             '14 days, or no contact for more than 60 days.\n'
             'Amber: renewal within 90 days, any open complaint, overdue invoices, no contact for '
             'more than 30 days, or the review date has passed.\n'
             'Green otherwise. SLA compliance is not part of it yet.')
    esgs_escalated = fields.Boolean(string='Escalation Flag', readonly=True, copy=False)

    def action_esgs_open_incidents(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Complaints / Incidents'),
                'res_model': 'esgs.account.incident', 'view_mode': 'list,form',
                'domain': [('partner_id', '=', self.id)], 'context': {'default_partner_id': self.id}}

    @api.model
    def _esgs_refresh_account_health(self):
        res = super()._esgs_refresh_account_health()
        today = fields.Date.context_today(self)
        year_start = date(today.year, 1, 1)
        elapsed = max((today - year_start).days + 1, 1) / 365.0
        accounts = self.search([('is_company', '=', True), ('esgs_account_status', '!=', False)])
        if not accounts:
            return res
        Move = self.env['account.move'].sudo()
        Contract = self.env['esgs.contract'].sudo()
        Incident = self.env['esgs.account.incident'].sudo()
        Job = self.env['esg.service.job'].sudo()
        for account in accounts:
            partners = self.search([('id', 'child_of', account.id)]).ids
            base = [('partner_id', 'in', partners), ('state', '=', 'posted'),
                    ('move_type', 'in', ('out_invoice', 'out_refund'))]
            revenue = sum(Move.search(base + [('invoice_date', '>=', year_start)]).mapped('amount_untaxed_signed'))
            unpaid = Move.search(base + [('payment_state', 'in', ('not_paid', 'partial'))])
            outstanding = sum(unpaid.mapped('amount_residual_signed'))
            overdue = sum(unpaid.filtered(
                lambda m: m.invoice_date_due and m.invoice_date_due < today).mapped('amount_residual_signed'))
            target = sum(Contract.search([
                ('partner_id', '=', account.id), ('state', 'in', ('signed', 'active'))]).mapped('annual_value'))
            jobs = Job.search_count([('partner_id', 'in', partners), ('create_date', '>=', year_start)])
            open_incidents = Incident.search([('partner_id', '=', account.id), ('state', '=', 'open')])
            oldest = max(open_incidents.mapped('age_days') or [0])
            quiet = (today - account.esgs_last_contact_date).days if account.esgs_last_contact_date else None
            review_overdue = bool(account.esgs_next_review_date and account.esgs_next_review_date < today)
            if account.esgs_account_status in ('at_risk', 'churned') or account.esgs_renewal_rag == 'red' \
                    or oldest > 14 or (quiet is not None and quiet > 60):
                health = 'red'
            elif account.esgs_renewal_rag == 'amber' or open_incidents or overdue > 0 \
                    or (quiet is not None and quiet > 30) or review_overdue:
                health = 'amber'
            else:
                health = 'green'
            vals = {
                'esgs_revenue_ytd': revenue,
                'esgs_revenue_target': target,
                'esgs_revenue_variance': round((revenue / (target * elapsed) - 1.0) * 100.0, 1) if target else 0.0,
                'esgs_outstanding_amount': outstanding,
                'esgs_overdue_amount': overdue,
                'esgs_jobs_ytd': jobs,
                'esgs_calls_variance': round((jobs / (account.esgs_calls_forecast * elapsed) - 1.0) * 100.0, 1)
                if account.esgs_calls_forecast else 0.0,
                'esgs_open_incident_count': len(open_incidents),
                'esgs_oldest_incident_days': oldest,
                'esgs_health_calc': health,
                'esgs_escalated': bool(account.esgs_escalation_manual or oldest > 7 or account.esgs_renewal_rag == 'red'),
            }
            account.write(vals)
        return res

    def action_esgs_refresh_health(self):
        self.env['res.partner'].sudo()._esgs_refresh_account_health()
        return True
