from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .port_call import DA_GROUPS, REPORT_TYPES


class EsgsPortCallDaLine(models.Model):
    """One charge across the three disbursement accounts: PDA, Sailing DA, FDA."""
    _name = 'esgs.port.call.da.line'
    _description = 'Port Call Disbursement Line'
    _order = 'is_agency_fee, sequence, id'

    port_call_id = fields.Many2one('esgs.port.call', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='port_call_id.company_id', store=True)
    currency_id = fields.Many2one(related='port_call_id.currency_id')
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one('product.product', string='Service', domain=[('type', '=', 'service')])
    name = fields.Char(string='Description', required=True)
    is_agency_fee = fields.Boolean(
        string='Agency Fee', help='Visible to the DA Team and Management only.')
    source = fields.Selection(
        [('port', 'Port Tariff'), ('vendor', 'Vendor (Non-tariff)'), ('internal', 'Internal'), ('fee', 'Agency Fee')],
        default='port', required=True)
    vendor_id = fields.Many2one('res.partner', string='Vendor / Port Authority')
    service_entry_id = fields.Many2one('esgs.port.call.service', string='Service Entry', ondelete='set null')
    pda_amount = fields.Monetary(string='PDA', currency_field='currency_id')
    sailing_amount = fields.Monetary(string='Sailing DA', currency_field='currency_id', groups=DA_GROUPS)
    fda_amount = fields.Monetary(string='FDA (Actual)', currency_field='currency_id', groups=DA_GROUPS)
    cost_amount = fields.Monetary(string='Vendor / Port Cost', currency_field='currency_id', groups=DA_GROUPS)
    variance = fields.Monetary(string='FDA vs PDA', currency_field='currency_id', compute='_compute_variance', groups=DA_GROUPS)
    invoice_expected = fields.Boolean(string='Invoice Expected', help='A vendor or port invoice must be received for this line.')
    invoice_received = fields.Boolean(string='Invoice Received')
    invoice_ref = fields.Char(string='Invoice / Voucher Ref.')
    invoice_date = fields.Date()
    bill_id = fields.Many2one('account.move', string='Vendor Bill', domain=[('move_type', '=', 'in_invoice')],
                              groups=DA_GROUPS)
    last_followup_on = fields.Date(string='Last Follow-up')
    ops_checked = fields.Boolean(string='Checked by Operations', help='Ticked by the PIC in the controlled review.')
    ops_note = fields.Char(string='Operations Note')

    @api.depends('fda_amount', 'pda_amount')
    def _compute_variance(self):
        for line in self:
            line.variance = line.fda_amount - line.pda_amount

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id and not self.name:
            self.name = self.product_id.display_name

    @api.onchange('is_agency_fee')
    def _onchange_is_agency_fee(self):
        if self.is_agency_fee:
            self.source = 'fee'
            self.name = self.name or _('Agency Fee')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('is_agency_fee') or vals.get('source') == 'fee':
                vals.update(is_agency_fee=True, source='fee')
                if not self.env.su and not self.env.user.has_group('esgs_port_call.group_pc_da') \
                        and not self.env.user.has_group('esgs_port_call.group_pc_management'):
                    raise UserError(_('Only the DA Team adds the Agency Fee.'))
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('is_agency_fee') or vals.get('source') == 'fee':
            if not self.env.su and not self.env.user.has_group('esgs_port_call.group_pc_da') \
                    and not self.env.user.has_group('esgs_port_call.group_pc_management'):
                raise UserError(_('Only the DA Team adds the Agency Fee.'))
        return super().write(vals)

    def action_mark_followup(self):
        self.write({'last_followup_on': fields.Date.context_today(self)})
        return True


class EsgsPortCallFund(models.Model):
    _name = 'esgs.port.call.fund'
    _description = 'Port Call Funds Received'
    _order = 'date desc, id desc'

    port_call_id = fields.Many2one('esgs.port.call', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='port_call_id.company_id', store=True)
    currency_id = fields.Many2one(related='port_call_id.currency_id')
    date = fields.Date(required=True, default=fields.Date.context_today)
    amount = fields.Monetary(currency_field='currency_id', required=True)
    reference = fields.Char(string='Bank / Remittance Reference', required=True)
    recorded_by_id = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True)
    note = fields.Char()


class EsgsPortCallService(models.Model):
    """Stage 5: what Operations did. Quantities and facts only, never values."""
    _name = 'esgs.port.call.service'
    _description = 'Port Call Service Entry'
    _order = 'date, id'

    port_call_id = fields.Many2one('esgs.port.call', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='port_call_id.company_id', store=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    product_id = fields.Many2one('product.product', string='Service', domain=[('type', '=', 'service')])
    name = fields.Char(string='Service Rendered', required=True)
    quantity = fields.Float(default=1.0)
    uom_id = fields.Many2one('uom.uom', string='Unit')
    vendor_id = fields.Many2one('res.partner', string='Vendor')
    is_additional = fields.Boolean(string='Additional (not on the PDA)')
    user_id = fields.Many2one('res.users', string='Entered By', default=lambda self: self.env.user, readonly=True)
    remarks = fields.Char()

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.name = self.name or self.product_id.display_name
            self.uom_id = self.uom_id or self.product_id.uom_id


class EsgsPortCallEvent(models.Model):
    _name = 'esgs.port.call.event'
    _description = 'Port Call Activity Log'
    _order = 'event_time desc, id desc'

    port_call_id = fields.Many2one('esgs.port.call', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='port_call_id.company_id', store=True)
    event_time = fields.Datetime(string='When', required=True, default=fields.Datetime.now)
    kind = fields.Selection(
        [('arrival', 'Arrival'), ('berthing', 'Berthing'), ('cargo', 'Cargo Progress'),
         ('service', 'Service'), ('departure', 'Departure'), ('other', 'Other')], default='other', required=True)
    name = fields.Char(string='What Happened', required=True)
    cargo_quantity = fields.Float(string='Cargo Handled (MT)')
    user_id = fields.Many2one('res.users', string='Entered By', default=lambda self: self.env.user, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        events = super().create(vals_list)
        stamps = {'arrival': 'arrived_on', 'berthing': 'berthed_on', 'departure': 'sailed_on'}
        for event in events:
            target = stamps.get(event.kind)
            if target and not event.port_call_id[target]:
                event.port_call_id[target] = event.event_time
        return events


class EsgsPortCallReport(models.Model):
    """Report content generated from the port call. Saved as a draft; a person sends it."""
    _name = 'esgs.port.call.report'
    _description = 'Port Call Report Draft'
    _order = 'id desc'

    port_call_id = fields.Many2one('esgs.port.call', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='port_call_id.company_id', store=True)
    report_type = fields.Selection(REPORT_TYPES, required=True)
    subject = fields.Char(required=True)
    body = fields.Html(sanitize=True)
    state = fields.Selection([('draft', 'Draft'), ('sent', 'Sent')], default='draft', required=True)
    sent_by_id = fields.Many2one('res.users', readonly=True)
    sent_on = fields.Datetime(readonly=True)

    def action_compose(self):
        """Open the email composer with the draft. Nothing is sent until the user presses Send."""
        self.ensure_one()
        call = self.port_call_id
        return {
            'type': 'ir.actions.act_window', 'res_model': 'mail.compose.message', 'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_model': 'esgs.port.call', 'default_res_ids': call.ids,
                'default_composition_mode': 'comment', 'default_subject': self.subject,
                'default_body': self.body, 'default_partner_ids': call.partner_id.ids,
                'esgs_report_id': self.id,
            },
        }

    def action_mark_sent(self):
        self.write({'state': 'sent', 'sent_by_id': self.env.uid, 'sent_on': fields.Datetime.now()})
        return True
