from odoo import _, api, fields, models
from odoo.exceptions import UserError

VESSEL_CATEGORIES = [
    ('general', 'General Cargo'), ('bulk', 'Bulk'), ('tanker', 'Tanker'), ('container', 'Container'),
    ('passenger', 'Passenger'), ('roro', 'Car Carrier / Ro-Ro / Livestock'), ('other', 'Other / Non-cargo'),
]
BASES = [
    ('fixed', 'Fixed amount'),
    ('per_gt', 'Fixed + rate per GT'),
    ('per_gt_day', 'Rate per GT per day'),
    ('per_loa_day', 'Rate per metre LOA per day'),
    ('per_cargo_ton', 'Rate per ton of cargo'),
    ('per_day', 'Rate per day'),
    ('per_100_nt', 'Rate per 100 NT'),
]


class EsgsPortTariff(models.Model):
    """One published port charge. The PDA is drafted from the lines that match the port call."""
    _name = 'esgs.port.tariff'
    _description = 'Port Tariff Charge'
    _order = 'sequence, id'

    name = fields.Char(string='Charge', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    port_ids = fields.Many2many('esg.port', string='Ports', required=True)
    vessel_category = fields.Selection(VESSEL_CATEGORIES, string='Vessel Type', help='Empty: every vessel type.')
    gt_from = fields.Float(string='GT From')
    gt_to = fields.Float(string='GT To', help='0: no upper limit.')
    basis = fields.Selection(BASES, required=True, default='fixed')
    fixed_amount = fields.Float(string='Fixed Amount')
    rate = fields.Float(digits=(12, 4))
    free_days = fields.Float(string='Days Not Charged', help='For per-day charges: days already covered by another charge.')
    minimum_amount = fields.Float(string='Minimum')
    currency_id = fields.Many2one(
        'res.currency', required=True, default=lambda self: self.env.ref('base.AED', raise_if_not_found=False))
    valid_from = fields.Date()
    valid_to = fields.Date()
    source = fields.Selection([('port', 'Port Tariff'), ('vendor', 'Vendor (Non-tariff)'), ('internal', 'ESGS Charge')], default='port', required=True)
    invoice_expected = fields.Boolean(default=True)
    tariff_reference = fields.Char(string='Tariff Reference', help='Document and item, e.g. "POF 1 Feb 2026, item 317.2".')
    note = fields.Char()

    def _matches(self, call, on_date):
        self.ensure_one()
        if call.port_id not in self.port_ids:
            return False
        if self.vessel_category and self.vessel_category != call.vessel_category:
            return False
        if self.valid_from and on_date < self.valid_from or self.valid_to and on_date > self.valid_to:
            return False
        gt = call.gross_tonnage
        if (self.gt_from or self.gt_to) and (gt < self.gt_from or (self.gt_to and gt > self.gt_to)):
            return False
        return True

    def _amount_for(self, call):
        """Amount in the tariff currency, and the quantity text shown on the line."""
        self.ensure_one()
        gt, loa, cargo = call.gross_tonnage, call.loa, call.cargo_quantity
        days = max((call.days_alongside or 0.0) - self.free_days, 0.0)
        if self.basis == 'fixed':
            amount, text = self.fixed_amount, ''
        elif self.basis == 'per_gt':
            amount, text = self.fixed_amount + self.rate * gt, _('%(gt)s GT x %(rate)s', gt=gt, rate=self.rate)
        elif self.basis == 'per_gt_day':
            amount, text = self.rate * gt * days, _('%(gt)s GT x %(days)s days x %(rate)s', gt=gt, days=days, rate=self.rate)
        elif self.basis == 'per_loa_day':
            amount, text = self.rate * loa * days, _('%(loa)s m x %(days)s days x %(rate)s', loa=loa, days=days, rate=self.rate)
        elif self.basis == 'per_100_nt':
            amount, text = self.rate * call.net_tonnage / 100.0, _('%(nt)s NT / 100 x %(rate)s', nt=call.net_tonnage, rate=self.rate)
        elif self.basis == 'per_cargo_ton':
            amount, text = self.rate * cargo, _('%(qty)s t x %(rate)s', qty=cargo, rate=self.rate)
        else:
            amount, text = self.rate * days, _('%(days)s days x %(rate)s', days=days, rate=self.rate)
        if amount and self.minimum_amount:
            amount = max(amount, self.minimum_amount)
        return amount, text


class EsgsPortCall(models.Model):
    _inherit = 'esgs.port.call'

    vessel_category = fields.Selection(VESSEL_CATEGORIES, string='Vessel Type', tracking=True)
    gross_tonnage = fields.Float(string='Gross Tonnage (GT)')
    net_tonnage = fields.Float(string='Net Tonnage (NT)')
    loa = fields.Float(string='LOA (m)')
    cargo_quantity = fields.Float(string='Cargo Quantity (t)')
    days_alongside = fields.Float(string='Days Alongside', default=1.0)
    tariff_currency_id = fields.Many2one(
        'res.currency', string='Tariff Currency', required=True,
        default=lambda self: self.env.ref('base.AED', raise_if_not_found=False) or self.env.company.currency_id)
    rate_mode = fields.Selection(
        [('daily', 'Daily rate'), ('manual', 'Entered manually')], string='Exchange Rate', default='daily', required=True)
    manual_rate = fields.Float(string='Manual Rate', digits=(12, 6),
                               help='Tariff currency per one unit of the document currency, e.g. 3.6725 AED per USD.')
    exchange_rate = fields.Float(string='Rate Applied', digits=(12, 6), compute='_compute_exchange_rate',
                                 help='Tariff currency per one unit of the document currency.')

    @api.depends('currency_id', 'tariff_currency_id', 'rate_mode', 'manual_rate', 'company_id')
    def _compute_exchange_rate(self):
        today = fields.Date.context_today(self)
        for call in self:
            if not call.currency_id or call.currency_id == call.tariff_currency_id:
                call.exchange_rate = 1.0
            elif call.rate_mode == 'manual':
                call.exchange_rate = call.manual_rate
            else:
                call.exchange_rate = self.env['res.currency']._get_conversion_rate(
                    call.currency_id, call.tariff_currency_id, call.company_id, today)

    def _tariff_to_document(self, amount):
        self.ensure_one()
        if self.currency_id == self.tariff_currency_id:
            return amount
        if not self.exchange_rate:
            raise UserError(_('Enter the exchange rate, or switch to the daily rate.'))
        return self.currency_id.round(amount / self.exchange_rate)

    def action_load_tariff(self):
        """Draft the PDA lines from the tariff. Amounts stay editable; reloading refreshes
        tariff lines while the PDA is still with the PIC or the DA Team."""
        Line = self.env['esgs.port.call.da.line']
        for call in self:
            if call.pda_state in ('final', 'sent'):
                raise UserError(_('The PDA is finalised. Tariff lines can no longer be reloaded.'))
            missing = [label for field, label in (
                ('port_id', _('Port')), ('vessel_category', _('Vessel Type')), ('gross_tonnage', _('Gross Tonnage')))
                if not call[field]]
            if missing:
                raise UserError(_('Fill in before loading the tariff: %s', ', '.join(missing)))
            on_date = fields.Date.to_date(call.eta) if call.eta else fields.Date.context_today(call)
            tariffs = self.env['esgs.port.tariff'].sudo().search(
                ['|', ('company_id', '=', False), ('company_id', '=', call.company_id.id)]
            ).filtered(lambda t: t._matches(call, on_date))
            if not tariffs:
                raise UserError(_('No tariff charge matches this port, vessel type and date. '
                                  'Check Port Calls > Configuration > Port Tariff.'))
            existing = {line.tariff_id.id: line for line in call.da_line_ids if line.tariff_id}
            for tariff in tariffs:
                amount, text = tariff._amount_for(call)
                if tariff.currency_id != call.tariff_currency_id:
                    amount = tariff.currency_id._convert(amount, call.tariff_currency_id, call.company_id, on_date)
                vals = {
                    'tariff_amount': amount, 'tariff_basis': text,
                    'pda_amount': call._tariff_to_document(amount),
                }
                if tariff.id in existing:
                    existing[tariff.id].write(vals)
                else:
                    Line.create(dict(vals, port_call_id=call.id, tariff_id=tariff.id, name=tariff.name,
                                     source=tariff.source, sequence=tariff.sequence,
                                     invoice_expected=tariff.invoice_expected))
        return True


class EsgsPortCallDaLine(models.Model):
    _inherit = 'esgs.port.call.da.line'

    tariff_id = fields.Many2one('esgs.port.tariff', string='Tariff Charge', ondelete='set null', readonly=True)
    tariff_currency_id = fields.Many2one(related='port_call_id.tariff_currency_id')
    tariff_amount = fields.Monetary(string='Tariff Amount', currency_field='tariff_currency_id', readonly=True)
    tariff_basis = fields.Char(string='Calculation', readonly=True)
