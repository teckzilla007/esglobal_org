import base64
import csv
import io

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

DA_GROUPS = 'esgs_port_call.group_pc_da,esgs_port_call.group_pc_management'
PDA_GROUPS = 'esgs_port_call.group_pc_pic,' + DA_GROUPS

STAGES = [
    ('enquiry', '1. Enquiry'), ('pda', '2. PDA'), ('pda_submission', '3. PDA Submission'),
    ('funds', '4. Funds Receipt'), ('operations', '5. Operations'), ('sailing_da', '6. Sailing DA'),
    ('invoices', '7. Vendor & Port Invoices'), ('fda', '8. FDA'), ('ops_review', '9. Operations Review'),
    ('fda_final', '10. FDA Submission'), ('done', 'Complete'), ('cancelled', 'Cancelled'),
]
REPORT_TYPES = [
    ('arrival', 'Arrival'), ('berthing', 'Berthing'), ('cargo', 'Cargo Progress'),
    ('daily_0800', 'Daily 0800'), ('daily_1800', 'Daily 1800'), ('sailing', 'Client Sailing'),
]


class EsgsPortCall(models.Model):
    _name = 'esgs.port.call'
    _description = 'Port Call'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Port Call No.', readonly=True, copy=False, default='New')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self.env.company.currency_id)
    stage = fields.Selection(STAGES, default='enquiry', required=True, tracking=True, copy=False, group_expand=True)

    # ---- Stage 1 -----------------------------------------------------------
    partner_id = fields.Many2one('res.partner', string='Customer / Principal', tracking=True)
    enquiry_subject = fields.Char(string='Enquiry Subject')
    enquiry_email_from = fields.Char(string='Enquiry From')
    enquiry_received_on = fields.Datetime(string='Enquiry Received', default=fields.Datetime.now)
    enquiry_body = fields.Html(string='Enquiry Details', sanitize=True)
    coordinator_id = fields.Many2one(
        'res.users', string='Created By (Coordinator)', default=lambda self: self.env.user, readonly=True)
    vessel_id = fields.Many2one(
        'esg.job.anchor', string='Vessel', domain="[('kind', '=', 'vessel')]", tracking=True)
    voyage = fields.Char(string='Voyage No.')
    port_id = fields.Many2one('esg.port', string='Port', tracking=True)
    berth = fields.Char(string='Berth / Anchorage')
    operation_id = fields.Many2one('esg.port.operation', string='Operation')
    cargo = fields.Char(string='Cargo / Quantity')
    eta = fields.Datetime(string='ETA', tracking=True)
    etd = fields.Datetime(string='ETD', tracking=True)
    arrived_on = fields.Datetime(string='Arrived')
    berthed_on = fields.Datetime(string='Berthed')
    sailed_on = fields.Datetime(string='Sailed', tracking=True)
    is_special_project = fields.Boolean(string='Special Project', tracking=True)
    category = fields.Selection(
        [('special', 'Special Project'), ('named', 'Named Client'), ('non_uae', 'Non-UAE'), ('port', 'Port')],
        compute='_compute_category', store=True, string='Port Call Category',
        help='Used to assign the PIC, and later to route approvals.')
    pic_id = fields.Many2one('res.users', string='PIC - Operations', tracking=True)
    order_id = fields.Many2one('sale.order', string='Quotation / Order', copy=False,
                               help='The sales quotation this port call came from, if any.')
    job_id = fields.Many2one('esg.service.job', string='Job', copy=False)

    # ---- Stages 2-3, 6, 8-10: the three disbursement accounts --------------
    da_line_ids = fields.One2many('esgs.port.call.da.line', 'port_call_id', string='Disbursement Lines',
                                  groups=PDA_GROUPS, copy=True)
    pda_state = fields.Selection(
        [('draft', 'Draft (PIC)'), ('with_da', 'With DA Team'), ('final', 'Finalised'), ('sent', 'Sent to Customer')],
        string='PDA', default='draft', tracking=True, copy=False)
    pda_sent_on = fields.Datetime(readonly=True, copy=False)
    sailing_state = fields.Selection(
        [('none', 'Not Started'), ('draft', 'Being Compiled'), ('sent', 'Sent to Customer')],
        string='Sailing DA', default='none', tracking=True, copy=False)
    sailing_sent_on = fields.Datetime(readonly=True, copy=False)
    fda_state = fields.Selection(
        [('none', 'Not Started'), ('draft', 'Being Compiled'), ('review', 'With Operations for Review'),
         ('reviewed', 'Reviewed'), ('sent', 'Sent to Customer')],
        string='FDA', default='none', tracking=True, copy=False)
    fda_sent_on = fields.Datetime(readonly=True, copy=False)
    agency_fee = fields.Monetary(
        string='Agency Fee', currency_field='currency_id', compute='_compute_totals', groups=DA_GROUPS)
    pda_total = fields.Monetary(string='PDA Total', currency_field='currency_id', compute='_compute_totals', groups=DA_GROUPS)
    sailing_total = fields.Monetary(string='Sailing DA Total', currency_field='currency_id', compute='_compute_totals', groups=DA_GROUPS)
    fda_total = fields.Monetary(string='FDA Total', currency_field='currency_id', compute='_compute_totals', groups=DA_GROUPS)
    vendor_cost_total = fields.Monetary(string='Vendor & Port Cost', currency_field='currency_id', compute='_compute_totals', groups=DA_GROUPS)

    # ---- Stage 4 -----------------------------------------------------------
    fund_ids = fields.One2many('esgs.port.call.fund', 'port_call_id', string='Funds Received', groups=DA_GROUPS)
    funds_received = fields.Monetary(currency_field='currency_id', compute='_compute_funds', groups=DA_GROUPS)
    funds_balance = fields.Monetary(
        string='Balance vs Latest DA', currency_field='currency_id', compute='_compute_funds', groups=DA_GROUPS,
        help='Positive: due from the customer. Negative: refund due to the customer.')
    funds_status = fields.Selection(
        [('awaited', 'Awaited'), ('partial', 'Part Received'), ('received', 'Received')],
        string='Financial Status', default='awaited', tracking=True, copy=False,
        help='Visible to everyone on the port call; the amounts are not.')

    # ---- Stage 5 -----------------------------------------------------------
    service_ids = fields.One2many('esgs.port.call.service', 'port_call_id', string='Service Entries')
    event_ids = fields.One2many('esgs.port.call.event', 'port_call_id', string='Daily Activity Log')
    report_ids = fields.One2many('esgs.port.call.report', 'port_call_id', string='Report Drafts')
    additional_service_count = fields.Integer(compute='_compute_counts')
    services_complete = fields.Boolean(string='Services Complete', readonly=True, copy=False, tracking=True)
    services_completed_on = fields.Datetime(readonly=True, copy=False)

    # ---- Stage 7 -----------------------------------------------------------
    invoice_pending_count = fields.Integer(string='Invoices Outstanding', compute='_compute_counts')

    # ---- Stage 9-10 --------------------------------------------------------
    review_observations = fields.Text(string='Operations Observations', copy=False)
    epromis_reference = fields.Char(string='ePromis Job Card No.', copy=False, tracking=True)
    epromis_exported_on = fields.Datetime(readonly=True, copy=False)
    active = fields.Boolean(default=True)

    # ------------------------------------------------------------------ compute
    @api.depends('is_special_project', 'partner_id.commercial_partner_id.esgs_named_client', 'port_id.country_id')
    def _compute_category(self):
        uae = self.env.ref('base.ae', raise_if_not_found=False)
        for call in self:
            if call.is_special_project:
                call.category = 'special'
            elif call.partner_id.commercial_partner_id.esgs_named_client:
                call.category = 'named'
            elif call.port_id.country_id and uae and call.port_id.country_id != uae:
                call.category = 'non_uae'
            else:
                call.category = 'port'

    @api.depends('da_line_ids.pda_amount', 'da_line_ids.sailing_amount', 'da_line_ids.fda_amount',
                 'da_line_ids.cost_amount', 'da_line_ids.is_agency_fee')
    def _compute_totals(self):
        for call in self:
            lines = call.sudo().da_line_ids
            call.pda_total = sum(lines.mapped('pda_amount'))
            call.sailing_total = sum(lines.mapped('sailing_amount'))
            call.fda_total = sum(lines.mapped('fda_amount'))
            call.vendor_cost_total = sum(lines.mapped('cost_amount'))
            fee = lines.filtered('is_agency_fee')
            call.agency_fee = sum(fee.mapped('fda_amount')) or sum(fee.mapped('sailing_amount')) or sum(fee.mapped('pda_amount'))

    @api.depends('fund_ids.amount', 'da_line_ids.pda_amount', 'da_line_ids.sailing_amount', 'da_line_ids.fda_amount')
    def _compute_funds(self):
        for call in self:
            received = sum(call.fund_ids.mapped('amount'))
            lines = call.sudo().da_line_ids
            latest = sum(lines.mapped('fda_amount')) if call.fda_state != 'none' else \
                sum(lines.mapped('sailing_amount')) if call.sailing_state != 'none' else sum(lines.mapped('pda_amount'))
            call.funds_received = received
            call.funds_balance = latest - received

    def _compute_counts(self):
        for call in self:
            call.additional_service_count = len(call.service_ids.filtered('is_additional'))
            call.invoice_pending_count = len(call.sudo().da_line_ids.filtered(
                lambda l: l.invoice_expected and not l.invoice_received))

    # ------------------------------------------------------------------ create
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('esgs.port.call') or 'New'
        calls = super().create(vals_list)
        for call in calls:
            if not call.pic_id:
                call._assign_pic()
        return calls

    @api.model
    def message_new(self, msg_dict, custom_values=None):
        """Stage 1: an enquiry arriving on the hub mailbox alias opens a port call at Enquiry."""
        values = dict(custom_values or {})
        values.setdefault('name', 'New')  # keep the sequence; the subject goes to enquiry_subject
        values.setdefault('enquiry_subject', msg_dict.get('subject') or _('Port call enquiry'))
        values.setdefault('enquiry_email_from', msg_dict.get('email_from') or msg_dict.get('from'))
        values.setdefault('enquiry_body', msg_dict.get('body'))
        if msg_dict.get('author_id'):
            values.setdefault('partner_id', msg_dict['author_id'])
        return super().message_new(msg_dict, custom_values=values)

    # ------------------------------------------------------------------ helpers
    def _users_in_group(self, xmlid):
        group = self.env.ref(xmlid, raise_if_not_found=False)
        if not group:
            return self.env['res.users']
        group = group.sudo()
        users = group.all_user_ids if 'all_user_ids' in group._fields else group.users
        company = self.company_id[:1] or self.env.company
        return users.filtered(lambda u: not u.share and u.active and company in u.company_ids)

    def _notify_users(self, users, summary, note=''):
        self.ensure_one()
        for user in users:
            self.activity_schedule('mail.mail_activity_data_todo', summary=summary, note=note, user_id=user.id)

    def _require_group(self, xmlid, what):
        if self.env.su or self.env.user.has_group('esgs_port_call.group_pc_management'):
            return
        if not self.env.user.has_group(xmlid):
            raise UserError(_('Only %s can do this.', what))

    def _assign_pic(self):
        Rule = self.env['esgs.port.call.pic.rule'].sudo()
        for call in self:
            rules = Rule.search([('company_id', '=', call.company_id.id)])
            pic = self.env['res.users']
            for rule in rules:
                if rule.applies_to == 'special' and call.category in ('special', 'named'):
                    pic = rule.user_id
                elif rule.applies_to == 'port' and call.category not in ('special', 'named') \
                        and call.port_id and call.port_id in rule.port_ids:
                    pic = rule.user_id
                elif rule.applies_to == 'default':
                    pic = rule.user_id
                if pic:
                    break
            if pic and pic != call.pic_id:
                call.pic_id = pic
                call._notify_users(pic, _('Port call allocated: %s', call.name),
                                   _('You are the PIC for this port call. Prepare the PDA.'))

    def action_assign_pic(self):
        self._assign_pic()
        for call in self:
            if not call.pic_id:
                raise UserError(_('No PIC rule matches this port call. Set the PIC by hand or add a rule '
                                  'under Port Calls > Configuration > PIC Rules.'))
        return True

    # ------------------------------------------------------------------ stage 1 -> 2
    def action_register(self):
        for call in self:
            missing = [label for field, label in (
                ('partner_id', _('Customer')), ('vessel_id', _('Vessel')), ('port_id', _('Port'))) if not call[field]]
            if missing:
                raise UserError(_('Fill in before registering the port call: %s', ', '.join(missing)))
            if not call.pic_id:
                call._assign_pic()
            if not call.pic_id:
                raise UserError(_('Set the PIC, or add a PIC rule for this port.'))
            call.stage = 'pda'
        return True

    # ------------------------------------------------------------------ stage 2 -> 3
    def action_pda_to_da(self):
        for call in self:
            if not call.sudo().da_line_ids.filtered(lambda l: not l.is_agency_fee):
                raise UserError(_('Add the PDA lines first.'))
            call.write({'pda_state': 'with_da', 'stage': 'pda_submission'})
            call._notify_users(call._users_in_group('esgs_port_call.group_pc_da'),
                               _('PDA for financial review: %s', call.name),
                               _('The PIC has drafted the PDA. Review it and add the Agency Fee.'))
        return True

    def action_pda_finalise(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if not call.da_line_ids.filtered('is_agency_fee'):
                raise UserError(_('Add the Agency Fee line before finalising the PDA.'))
            call.pda_state = 'final'
        return True

    def action_pda_sent(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.pda_state != 'final':
                raise UserError(_('Finalise the PDA before sending it.'))
            call.write({'pda_state': 'sent', 'pda_sent_on': fields.Datetime.now(), 'stage': 'funds'})
        return True

    # ------------------------------------------------------------------ stage 4 -> 5
    def action_funds_verified(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if not call.fund_ids:
                raise UserError(_('Record the funds received against the port call first.'))
            call.write({
                'funds_status': 'received' if call.funds_balance <= 0 else 'partial',
                'stage': 'operations',
            })
            if call.pic_id:
                call._notify_users(call.pic_id, _('Funds recorded: %s', call.name),
                                   _('Financial status updated. The port call proceeds.'))
        return True

    def action_proceed_without_funds(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        self.write({'stage': 'operations'})
        return True

    # ------------------------------------------------------------------ stage 5 -> 6
    def action_services_complete(self):
        for call in self:
            if call.env.user != call.pic_id:
                call._require_group('esgs_port_call.group_pc_da', _('the PIC'))
            if not call.sailed_on:
                raise UserError(_('Record the sailing date and time first.'))
            call.write({'services_complete': True, 'services_completed_on': fields.Datetime.now(),
                        'stage': 'sailing_da'})
            call._notify_users(call._users_in_group('esgs_port_call.group_pc_da'),
                               _('All services complete: %s', call.name),
                               _('The vessel has sailed. Review the service records and compile the Sailing DA.'))
        return True

    def action_compile_sailing_da(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        Line = self.env['esgs.port.call.da.line']
        for call in self:
            for line in call.da_line_ids.filtered(lambda l: not l.sailing_amount):
                line.sailing_amount = line.pda_amount
            listed = call.da_line_ids.mapped('service_entry_id')
            for entry in call.service_ids.filtered(lambda s: s.is_additional and s not in listed):
                Line.create({
                    'port_call_id': call.id, 'name': entry.name, 'service_entry_id': entry.id,
                    'vendor_id': entry.vendor_id.id, 'source': 'vendor' if entry.vendor_id else 'internal',
                    'invoice_expected': bool(entry.vendor_id),
                })
            call.sailing_state = 'draft'
        return True

    def action_sailing_sent(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.sailing_state != 'draft':
                raise UserError(_('Compile the Sailing DA first.'))
            call.write({'sailing_state': 'sent', 'sailing_sent_on': fields.Datetime.now(), 'stage': 'invoices'})
        return True

    # ------------------------------------------------------------------ stage 7 -> 8
    def action_compile_fda(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            pending = call.da_line_ids.filtered(lambda l: l.invoice_expected and not l.invoice_received)
            if pending:
                raise UserError(_('These vendor or port invoices are still outstanding: %s',
                                  ', '.join(pending.mapped('name'))))
            for line in call.da_line_ids.filtered(lambda l: not l.fda_amount):
                line.fda_amount = line.sailing_amount or line.pda_amount
            call.write({'fda_state': 'draft', 'stage': 'fda'})
        return True

    def action_fda_to_review(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.fda_state not in ('draft', 'reviewed'):
                raise UserError(_('Compile the FDA first.'))
            call.write({'fda_state': 'review', 'stage': 'ops_review', 'review_observations': False})
            if call.pic_id:
                call._notify_users(call.pic_id, _('FDA ready for operational review: %s', call.name),
                                   _('Review the service lines against your operational records. '
                                     'Amounts and the Agency Fee are not shown.'))
        return True

    # ------------------------------------------------------------------ stage 9
    def action_review_ok(self):
        for call in self:
            if call.fda_state != 'review':
                raise UserError(_('The FDA is not with Operations for review.'))
            call.write({'fda_state': 'reviewed', 'stage': 'fda_final'})
            call._notify_users(call._users_in_group('esgs_port_call.group_pc_da'),
                               _('Operations review done, no changes: %s', call.name))
        return True

    def action_review_observations(self):
        for call in self:
            if call.fda_state != 'review':
                raise UserError(_('The FDA is not with Operations for review.'))
            if not (call.review_observations or '').strip():
                raise UserError(_('Write your observations and corrections first.'))
            call.write({'fda_state': 'draft', 'stage': 'fda'})
            call._notify_users(call._users_in_group('esgs_port_call.group_pc_da'),
                               _('Operations observations on the FDA: %s', call.name), call.review_observations)
        return True

    # ------------------------------------------------------------------ stage 10
    def action_fda_sent(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.fda_state != 'reviewed':
                raise UserError(_('The FDA goes to the customer after the operations review.'))
            call.write({'fda_state': 'sent', 'fda_sent_on': fields.Datetime.now()})
        return True

    def action_export_epromis(self):
        """ePromis job card entries for the FDA charges and vendor costs, as a CSV attachment."""
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        self.ensure_one()
        if self.fda_state != 'sent':
            raise UserError(_('Send the FDA to the customer before posting to ePromis.'))
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(['Port Call', 'Vessel', 'Voyage', 'Port', 'Customer', 'Line', 'Source',
                         'Vendor', 'Vendor Bill Ref', 'Cost', 'FDA Charge', 'Currency'])
        for line in self.da_line_ids:
            writer.writerow([
                self.name, self.vessel_id.name or '', self.voyage or '', self.port_id.display_name or '',
                self.partner_id.display_name or '', line.name, dict(line._fields['source'].selection).get(line.source, ''),
                line.vendor_id.display_name or '', line.invoice_ref or '', line.cost_amount, line.fda_amount,
                self.currency_id.name])
        attachment = self.env['ir.attachment'].create({
            'name': 'ePromis_%s.csv' % self.name.replace('/', '_'),
            'datas': base64.b64encode(buffer.getvalue().encode('utf-8-sig')),
            'res_model': self._name, 'res_id': self.id, 'mimetype': 'text/csv',
        })
        self.write({'epromis_exported_on': fields.Datetime.now(), 'stage': 'done'})
        self.message_post(body=_('ePromis job card file generated.'), attachment_ids=attachment.ids)
        return {'type': 'ir.actions.act_url', 'url': '/web/content/%s?download=true' % attachment.id, 'target': 'self'}

    def action_cancel(self):
        self.write({'stage': 'cancelled'})
        return True

    # ------------------------------------------------------------------ reports
    def _report_facts(self):
        self.ensure_one()

        def fmt(value):
            return fields.Datetime.context_timestamp(self, value).strftime('%d-%b-%Y %H:%M') if value else '-'
        return [
            (_('Vessel'), self.vessel_id.name or '-'), (_('Voyage'), self.voyage or '-'),
            (_('Port'), self.port_id.display_name or '-'), (_('Berth / Anchorage'), self.berth or '-'),
            (_('Operation'), self.operation_id.name or '-'), (_('Cargo'), self.cargo or '-'),
            (_('ETA'), fmt(self.eta)), (_('Arrived'), fmt(self.arrived_on)), (_('Berthed'), fmt(self.berthed_on)),
            (_('ETD'), fmt(self.etd)), (_('Sailed'), fmt(self.sailed_on)),
        ]

    def action_generate_report(self):
        """Build a report draft from the port call data. Drafts are never sent automatically."""
        self.ensure_one()
        report_type = self.env.context.get('report_type') or 'daily_0800'
        label = dict(REPORT_TYPES)[report_type]
        rows = Markup('').join(
            Markup('<tr><td style="padding:2px 12px 2px 0"><b>%s</b></td><td>%s</td></tr>') % (k, v)
            for k, v in self._report_facts())
        events = self.event_ids.sorted('event_time', reverse=True)[:12].sorted('event_time')
        log = Markup('').join(
            Markup('<li>%s: %s</li>') % (
                fields.Datetime.context_timestamp(self, e.event_time).strftime('%d-%b %H:%M'), e.name)
            for e in events)
        body = Markup('<p>%s</p><table>%s</table>') % (_('Good day, please find the %s report below.', label), rows)
        if log:
            body += Markup('<p><b>%s</b></p><ul>%s</ul>') % (_('Activity log'), log)
        body += Markup('<p>%s</p>') % _('Best regards')
        report = self.env['esgs.port.call.report'].create({
            'port_call_id': self.id, 'report_type': report_type,
            'subject': '%s - %s - %s' % (self.vessel_id.name or self.name, label, self.port_id.name or ''),
            'body': body,
        })
        return {'type': 'ir.actions.act_window', 'res_model': 'esgs.port.call.report',
                'res_id': report.id, 'view_mode': 'form', 'target': 'new'}
