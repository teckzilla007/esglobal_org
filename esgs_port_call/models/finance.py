import base64
import io

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import xlsxwriter

from .port_call import DA_GROUPS


class EsgsPortCallDaLine(models.Model):
    _inherit = 'esgs.port.call.da.line'

    approver_checked = fields.Boolean(string='Reviewed by Approver', readonly=True, copy=False)
    vat_rate = fields.Float(string='VAT %', help='Output VAT charged to the customer on the FDA.')
    cost_vat_rate = fields.Float(string='Cost VAT %', groups=DA_GROUPS, help='Input VAT on the vendor or port invoice.')
    fda_tariff_amount = fields.Monetary(
        string='FDA Actual (Tariff Currency)', currency_field='tariff_currency_id', groups=DA_GROUPS,
        help='Actual charge in the tariff currency. "Apply FDA Rate" converts it at the bank remittance rate.')
    fda_vat = fields.Monetary(string='FDA VAT', currency_field='currency_id', compute='_compute_fda_vat', groups=DA_GROUPS)

    @api.depends('fda_amount', 'vat_rate')
    def _compute_fda_vat(self):
        for line in self:
            line.fda_vat = line.fda_amount * line.vat_rate / 100.0


class EsgsPortCall(models.Model):
    _inherit = 'esgs.port.call'

    co_pic_ids = fields.Many2many('res.users', 'esgs_port_call_co_pic_rel', 'call_id', 'user_id', string='Additional PICs')
    fda_rate = fields.Float(
        string='FDA Rate (Bank Remittance)', digits=(12, 6), groups=DA_GROUPS, copy=False,
        help='Tariff currency per one unit of the document currency, as evidenced by the bank remittance slip.')
    fda_remittance_ref = fields.Char(string='Remittance Slip Ref.', groups=DA_GROUPS, copy=False)
    fda_vat_total = fields.Monetary(string='FDA VAT', currency_field='currency_id', compute='_compute_fda_vat_total', groups=DA_GROUPS)
    fda_total_incl = fields.Monetary(string='FDA Total incl. VAT', currency_field='currency_id', compute='_compute_fda_vat_total', groups=DA_GROUPS)
    invoice_id = fields.Many2one('account.move', string='FDA Tax Invoice', readonly=True, copy=False, groups=DA_GROUPS)

    @api.depends('da_line_ids.fda_amount', 'da_line_ids.vat_rate')
    def _compute_fda_vat_total(self):
        for call in self:
            lines = call.sudo().da_line_ids
            vat = sum(l.fda_amount * l.vat_rate / 100.0 for l in lines)
            call.fda_vat_total = vat
            call.fda_total_incl = sum(lines.mapped('fda_amount')) + vat

    def _fda_rate_applied(self):
        self.ensure_one()
        if self.currency_id == self.tariff_currency_id:
            return 1.0
        return self.fda_rate or self.exchange_rate

    def action_apply_fda_rate(self):
        """Convert the FDA actuals keyed in the tariff currency at the bank remittance rate."""
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.currency_id != call.tariff_currency_id and not call.fda_rate:
                raise UserError(_('Enter the FDA rate from the bank remittance slip first.'))
            rate = call._fda_rate_applied()
            for line in call.da_line_ids.filtered('fda_tariff_amount'):
                line.fda_amount = call.currency_id.round(line.fda_tariff_amount / rate)
        return True

    def action_create_fda_invoice(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        self.ensure_one()
        if self.fda_state not in ('approved', 'sent'):
            raise UserError(_('The FDA has to be approved before the tax invoice is created.'))
        if not self.invoice_id:
            Tax = self.env['account.tax'].sudo()
            lines = []
            for line in self.da_line_ids.filtered('fda_amount'):
                tax = Tax.browse()
                if line.vat_rate:
                    tax = Tax.search([
                        ('company_id', '=', self.company_id.id), ('type_tax_use', '=', 'sale'),
                        ('amount_type', '=', 'percent'), ('amount', '=', line.vat_rate)], limit=1)
                    if not tax:
                        raise UserError(_('No sales tax of %(rate)s%% exists for %(company)s.',
                                          rate=line.vat_rate, company=self.company_id.name))
                lines.append(Command.create({
                    'name': line.name, 'quantity': 1.0, 'price_unit': line.fda_amount,
                    'tax_ids': [Command.set(tax.ids)]}))
            if not lines:
                raise UserError(_('The FDA has no amounts to invoice.'))
            self.invoice_id = self.env['account.move'].sudo().with_company(self.company_id).create({
                'move_type': 'out_invoice', 'partner_id': self.partner_id.id, 'currency_id': self.currency_id.id,
                'invoice_origin': self.name, 'ref': '%s %s' % (self.vessel_id.name or '', self.voyage or ''),
                'invoice_line_ids': lines,
            })
            self.message_post(body=_('Draft tax invoice created from the FDA.'))
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': self.invoice_id.id,
                'view_mode': 'form'}

    def action_export_epromis(self):
        """ePromis job card in the client's layout: costing and sales input in the tariff currency."""
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        self.ensure_one()
        if self.fda_state != 'sent':
            raise UserError(_('Send the FDA to the customer before posting to ePromis.'))
        rate = self._fda_rate_applied() or 1.0
        cur = self.tariff_currency_id.name
        buffer = io.BytesIO()
        book = xlsxwriter.Workbook(buffer, {'in_memory': True})
        sheet = book.add_worksheet('JOB CARD')
        bold = book.add_format({'bold': True})
        head = book.add_format({'bold': True, 'border': 1, 'align': 'center', 'text_wrap': True})
        cell = book.add_format({'border': 1})
        num = book.add_format({'border': 1, 'num_format': '#,##0.00'})
        title = book.add_format({'bold': True, 'font_size': 14, 'align': 'center'})
        sheet.set_column(0, 0, 48)
        sheet.set_column(1, 11, 13)
        sheet.merge_range(1, 0, 1, 11, 'JOB CARD', title)
        partner = self.partner_id

        def day(value):
            return fields.Datetime.context_timestamp(self, value).strftime('%d-%b-%Y') if value else ''
        left = [("CLIENT'S NAME", partner.name or ''), ('CONTACT PERSON', partner.child_ids[:1].name or ''),
                ('CONTACT NUMBER', partner.phone or ''), ('ADDRESS', partner.contact_address_inline if 'contact_address_inline' in partner._fields else (partner.street or '')),
                ('JOB TYPE', dict(self._fields['category'].selection).get(self.category, '')),
                ('VESSEL NAME', self.vessel_id.name or '')]
        right = [('ARRIVAL DATE', day(self.arrived_on or self.eta)), ('DEPARTURE DATE', day(self.sailed_on)),
                 ('JOB NO.', self.epromis_reference or self.name), ('PORT SITE', self.port_id.display_name or ''),
                 ('JOB COMPLETION', day(self.services_completed_on)), ('INVOICE DATE', day(self.fda_sent_on))]
        for i, ((l_key, l_val), (r_key, r_val)) in enumerate(zip(left, right)):
            sheet.write(3 + i, 0, l_key, bold)
            sheet.write(3 + i, 1, l_val)
            sheet.write(3 + i, 6, r_key, bold)
            sheet.write(3 + i, 8, r_val)
        sheet.write(9, 7, 'FDA IN %s' % cur, bold)
        sheet.write(10, 0, 'JOB PARTICULARS', head)
        sheet.merge_range(10, 1, 10, 4, 'COSTING-%s' % cur, head)
        sheet.merge_range(10, 5, 10, 10, 'SALES INPUT-%s' % cur, head)
        for col, label in enumerate(['', 'DIRECT COST', 'VAT RATE', 'INPUT TAX', 'TOTAL COST', 'PRICES', 'UNIT',
                                     'TOTAL', 'VAT RATE', 'OUTPUT VAT', 'TOTAL']):
            sheet.write(11, col, label, head)
        row = 12
        totals = dict.fromkeys(('cost', 'input', 'cost_total', 'sales', 'output', 'sales_total'), 0.0)
        for line in self.da_line_ids.sorted(lambda l: (not l.is_agency_fee, l.sequence, l.id)):
            cost = line.cost_amount * rate
            input_tax = cost * line.cost_vat_rate / 100.0
            price = line.fda_amount * rate
            output_tax = price * line.vat_rate / 100.0
            sheet.write(row, 0, line.name, cell)
            for col, value in enumerate([cost, line.cost_vat_rate / 100.0, input_tax, cost + input_tax, price, 1,
                                         price, line.vat_rate / 100.0, output_tax, price + output_tax], start=1):
                sheet.write(row, col, value, num)
            for key, value in (('cost', cost), ('input', input_tax), ('cost_total', cost + input_tax),
                               ('sales', price), ('output', output_tax), ('sales_total', price + output_tax)):
                totals[key] += value
            row += 1
        sheet.write(row, 0, 'TOTAL', head)
        for col, key in ((1, 'cost'), (3, 'input'), (4, 'cost_total'), (7, 'sales'), (9, 'output'), (10, 'sales_total')):
            sheet.write(row, col, totals[key], num)
        gross = totals['sales'] - totals['cost']
        vat_payable = totals['output'] - totals['input']
        for offset, (label, value) in enumerate([
                ('GROSS INCOME BEFORE VAT', gross), ('VAT PAYABLE (OUTPUT LESS INPUT)', vat_payable),
                ('GROSS INCOME', gross)], start=2):
            sheet.write(row + offset, 0, label, bold)
            sheet.write(row + offset, 10, value, num)
        sign = row + 7
        approvals = self.approval_ids.filtered(lambda a: a.document == 'fda' and a.state == 'approved').sorted('tier')
        sheet.write(sign, 0, 'PREPARED BY:', bold)
        sheet.write(sign, 2, 'CHECKED AND VERIFIED BY', bold)
        sheet.write(sign, 8, 'APPROVED BY', bold)
        sheet.write(sign + 1, 0, self.env.user.name)
        sheet.write(sign + 1, 2, approvals[:1].decided_by_id.name or '')
        sheet.write(sign + 1, 8, approvals[-1:].decided_by_id.name or '')
        book.close()
        attachment = self.env['ir.attachment'].create({
            'name': 'JobCard_%s.xlsx' % self.name.replace('/', '_'),
            'datas': base64.b64encode(buffer.getvalue()), 'res_model': self._name, 'res_id': self.id,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        self.write({'epromis_exported_on': fields.Datetime.now(), 'stage': 'done'})
        self.message_post(body=_('ePromis job card generated.'), attachment_ids=attachment.ids)
        return {'type': 'ir.actions.act_url', 'url': '/web/content/%s?download=true' % attachment.id, 'target': 'self'}
