from odoo import _, api, fields, models
from odoo.exceptions import UserError

DOCUMENTS = [('pda', 'PDA'), ('sailing', 'Sailing DA'), ('fda', 'FDA')]
AMOUNT_FIELD = {'pda': 'pda_amount', 'sailing': 'sailing_amount', 'fda': 'fda_amount'}
STATE_FIELD = {'pda': 'pda_state', 'sailing': 'sailing_state', 'fda': 'fda_state'}
APPROVED_STATE = {'pda': 'final', 'sailing': 'approved', 'fda': 'approved'}
REJECTED_STATE = {'pda': 'with_da', 'sailing': 'draft', 'fda': 'reviewed'}


class EsgsPortCallApprovalRule(models.Model):
    """Who approves the PDA, Sailing DA and FDA. First matching rule wins.

    Tier 1 is optional. The last tier is Tier 2, or the "above limit" approvers
    when the document value is over the limit.
    """
    _name = 'esgs.port.call.approval.rule'
    _description = 'Port Call Approval Rule'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    applies_to = fields.Selection(
        [('special', 'Special Project or Named Client'), ('non_uae', 'Non-UAE Port (HUB)'), ('port', 'By Port'),
         ('default', 'Everything Else')],
        required=True, default='port',
        help='Rules are read in sequence and the first match wins, so put Special Project above By Port.')
    port_ids = fields.Many2many('esg.port', string='Ports')
    tier1_user_ids = fields.Many2many(
        'res.users', 'esgs_pc_appr_rule_t1_rel', 'rule_id', 'user_id', string='Tier 1 Approvers',
        help='Any one of them approves. Leave empty for a single-tier approval.')
    tier2_user_ids = fields.Many2many(
        'res.users', 'esgs_pc_appr_rule_t2_rel', 'rule_id', 'user_id', string='Tier 2 Approvers',
        help='Any one of them gives the final approval.')
    amount_limit = fields.Float(string='Value Limit')
    limit_currency_id = fields.Many2one(
        'res.currency', string='Limit Currency', default=lambda self: self.env.ref('base.USD', raise_if_not_found=False))
    above_limit_user_ids = fields.Many2many(
        'res.users', 'esgs_pc_appr_rule_over_rel', 'rule_id', 'user_id', string='Final Approvers Above Limit')


class EsgsPortCallApproval(models.Model):
    _name = 'esgs.port.call.approval'
    _description = 'Port Call Approval'
    _order = 'id desc'

    port_call_id = fields.Many2one('esgs.port.call', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='port_call_id.company_id', store=True)
    rule_id = fields.Many2one('esgs.port.call.approval.rule', ondelete='set null')
    document = fields.Selection(DOCUMENTS, required=True)
    tier = fields.Integer(default=1)
    is_final = fields.Boolean(string='Final Tier')
    over_limit = fields.Boolean(string='Above Limit')
    approver_ids = fields.Many2many('res.users', 'esgs_pc_approval_user_rel', 'approval_id', 'user_id', string='Approvers')
    state = fields.Selection(
        [('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'), ('cancelled', 'Cancelled')],
        default='pending', required=True)
    amount = fields.Float(string='Document Value')
    currency_id = fields.Many2one('res.currency')
    requested_by_id = fields.Many2one('res.users', string='Requested By', default=lambda self: self.env.user)
    requested_on = fields.Datetime(default=fields.Datetime.now)
    lines_reviewed_by_id = fields.Many2one('res.users', string='Lines Reviewed By')
    lines_reviewed_on = fields.Datetime(string='Lines Reviewed On')
    lines_reviewed_count = fields.Integer(string='Lines Reviewed')
    decided_by_id = fields.Many2one('res.users', string='Decided By')
    decided_on = fields.Datetime(string='Decided On')
    comment = fields.Text()


class EsgsPortCall(models.Model):
    _inherit = 'esgs.port.call'

    pda_state = fields.Selection(selection_add=[('approval', 'Awaiting Approval'), ('final',)])
    sailing_state = fields.Selection(selection_add=[('approval', 'Awaiting Approval'), ('approved', 'Approved'), ('sent',)])
    fda_state = fields.Selection(selection_add=[('approval', 'Awaiting Approval'), ('approved', 'Approved'), ('sent',)])
    approval_ids = fields.One2many('esgs.port.call.approval', 'port_call_id', string='Approvals')
    pending_approval_id = fields.Many2one('esgs.port.call.approval', compute='_compute_pending_approval')
    can_approve = fields.Boolean(compute='_compute_pending_approval')
    approval_comment = fields.Text(string='Approver Comment', copy=False)

    @api.depends('approval_ids.state', 'approval_ids.approver_ids')
    @api.depends_context('uid')
    def _compute_pending_approval(self):
        for call in self:
            pending = call.approval_ids.filtered(lambda a: a.state == 'pending')[:1]
            call.pending_approval_id = pending
            call.can_approve = bool(pending) and (self.env.su or self.env.user in pending.approver_ids)

    def _match_rule(self, rules):
        """First rule matching this port call; shared by PIC and approval rules."""
        self.ensure_one()
        for rule in rules:
            if rule.applies_to == 'special' and self.category in ('special', 'named'):
                return rule
            if rule.applies_to == 'non_uae' and self.category == 'non_uae':
                return rule
            if rule.applies_to == 'port' and self.port_id and self.port_id in rule.port_ids:
                return rule
            if rule.applies_to == 'default':
                return rule
        return rules.browse()

    def _document_total(self, document):
        self.ensure_one()
        return sum(self.sudo().da_line_ids.mapped(AMOUNT_FIELD[document]))

    def _request_approval(self, document):
        Approval = self.env['esgs.port.call.approval'].sudo()
        label = dict(DOCUMENTS)[document]
        for call in self:
            rule = call._match_rule(self.env['esgs.port.call.approval.rule'].sudo().search(
                [('company_id', '=', call.company_id.id)]))
            if not rule:
                raise UserError(_('No approval rule matches this port call. Ask Management to add one under '
                                  'Port Calls > Configuration > Approval Rules.'))
            total = call._document_total(document)
            over = False
            if rule.amount_limit and rule.above_limit_user_ids and rule.limit_currency_id:
                in_limit_currency = call.currency_id._convert(
                    total, rule.limit_currency_id, call.company_id, fields.Date.context_today(call))
                over = in_limit_currency > rule.amount_limit
            final_users = rule.above_limit_user_ids if over else rule.tier2_user_ids
            first_users = rule.tier1_user_ids or final_users
            if not first_users:
                raise UserError(_('Approval rule "%s" has no approvers.', rule.name))
            call.approval_ids.filtered(lambda a: a.state == 'pending' and a.document == document).sudo().write(
                {'state': 'cancelled'})
            call.sudo().da_line_ids.write({'approver_checked': False})
            Approval.create({
                'port_call_id': call.id, 'rule_id': rule.id, 'document': document, 'tier': 1,
                'is_final': not rule.tier1_user_ids or not final_users, 'over_limit': over,
                'approver_ids': [(6, 0, first_users.ids)], 'amount': total, 'currency_id': call.currency_id.id,
                'requested_by_id': self.env.uid,
            })
            call.write({STATE_FIELD[document]: 'approval', 'approval_comment': False})
            call._notify_users(first_users, _('%(doc)s for approval: %(name)s', doc=label, name=call.name),
                               _('Review the line items, confirm the review, then approve or reject.'))
        return True

    def _pending_for_user(self):
        self.ensure_one()
        approval = self.approval_ids.filtered(lambda a: a.state == 'pending')[:1]
        if not approval:
            raise UserError(_('Nothing is waiting for approval on this port call.'))
        if not self.env.su and self.env.user not in approval.approver_ids:
            raise UserError(_('This approval is assigned to: %s', ', '.join(approval.approver_ids.mapped('name'))))
        return approval.sudo()

    def action_confirm_lines_reviewed(self):
        for call in self:
            approval = call._pending_for_user()
            lines = call.sudo().da_line_ids
            lines.write({'approver_checked': True})
            approval.write({'lines_reviewed_by_id': self.env.uid, 'lines_reviewed_on': fields.Datetime.now(),
                            'lines_reviewed_count': len(lines)})
            call.message_post(body=_('%(user)s confirmed review of %(count)s line items (%(doc)s, tier %(tier)s).',
                                     user=self.env.user.name, count=len(lines),
                                     doc=dict(DOCUMENTS)[approval.document], tier=approval.tier))
        return True

    def action_approve(self):
        for call in self:
            approval = call._pending_for_user()
            label = dict(DOCUMENTS)[approval.document]
            if approval.lines_reviewed_by_id != self.env.user:
                raise UserError(_('Confirm that you have reviewed the line items before approving.'))
            approval.write({'state': 'approved', 'decided_by_id': self.env.uid, 'decided_on': fields.Datetime.now(),
                            'comment': call.approval_comment})
            rule = approval.rule_id
            if not approval.is_final and rule:
                final_users = rule.above_limit_user_ids if approval.over_limit else rule.tier2_user_ids
                call.sudo().da_line_ids.write({'approver_checked': False})
                self.env['esgs.port.call.approval'].sudo().create({
                    'port_call_id': call.id, 'rule_id': rule.id, 'document': approval.document, 'tier': 2,
                    'is_final': True, 'over_limit': approval.over_limit, 'approver_ids': [(6, 0, final_users.ids)],
                    'amount': call._document_total(approval.document), 'currency_id': call.currency_id.id,
                    'requested_by_id': approval.requested_by_id.id,
                })
                call.sudo().approval_comment = False
                call._notify_users(final_users, _('%(doc)s for final approval: %(name)s', doc=label, name=call.name),
                                   _('Tier 1 approved by %s.', self.env.user.name))
            else:
                call.sudo().write({STATE_FIELD[approval.document]: APPROVED_STATE[approval.document]})
                call._notify_users(call._users_in_group('esgs_port_call.group_pc_da') - self.env.user,
                                   _('%(doc)s approved, ready for the customer: %(name)s', doc=label, name=call.name))
        return True

    def action_reject(self):
        for call in self:
            approval = call._pending_for_user()
            label = dict(DOCUMENTS)[approval.document]
            if not (call.approval_comment or '').strip():
                raise UserError(_('Write what has to be corrected in the Approver Comment before rejecting.'))
            approval.write({'state': 'rejected', 'decided_by_id': self.env.uid, 'decided_on': fields.Datetime.now(),
                            'comment': call.approval_comment})
            call.sudo().write({STATE_FIELD[approval.document]: REJECTED_STATE[approval.document]})
            call._notify_users(call._users_in_group('esgs_port_call.group_pc_da') - self.env.user,
                               _('%(doc)s rejected, amend and resubmit: %(name)s', doc=label, name=call.name),
                               call.approval_comment)
        return True

    # ---- submissions ---------------------------------------------------------
    def action_pda_finalise(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.pda_state != 'with_da':
                raise UserError(_('The PDA is not with the DA Team.'))
            if not call.da_line_ids.filtered('is_agency_fee'):
                raise UserError(_('Add the Agency Fee line before submitting the PDA.'))
        return self._request_approval('pda')

    def action_sailing_submit(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.sailing_state != 'draft':
                raise UserError(_('Compile the Sailing DA first.'))
        return self._request_approval('sailing')

    def action_sailing_sent(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.sailing_state != 'approved':
                raise UserError(_('The Sailing DA has to be approved before it is sent.'))
            call.write({'sailing_state': 'sent', 'sailing_sent_on': fields.Datetime.now(), 'stage': 'invoices'})
        return True

    def action_fda_submit(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.fda_state != 'reviewed':
                raise UserError(_('The FDA goes for approval after the operations review.'))
        return self._request_approval('fda')

    def action_fda_sent(self):
        self._require_group('esgs_port_call.group_pc_da', _('the DA Team'))
        for call in self:
            if call.fda_state != 'approved':
                raise UserError(_('The FDA has to be approved before it is sent.'))
            call.write({'fda_state': 'sent', 'fda_sent_on': fields.Datetime.now()})
        return True

    # ---- PIC allocation with co-PICs ----------------------------------------
    def _assign_pic(self):
        Rule = self.env['esgs.port.call.pic.rule'].sudo()
        for call in self:
            rule = call._match_rule(Rule.search([('company_id', '=', call.company_id.id)]))
            if not rule or rule.user_id == call.pic_id:
                continue
            call.write({'pic_id': rule.user_id.id, 'co_pic_ids': [(6, 0, rule.co_user_ids.ids)]})
            call._notify_users(rule.user_id | rule.co_user_ids, _('Port call allocated: %s', call.name),
                               _('You are the PIC for this port call. Prepare the PDA.'))


class EsgsPortCallPicRule(models.Model):
    _inherit = 'esgs.port.call.pic.rule'

    applies_to = fields.Selection(
        selection_add=[('non_uae', 'Non-UAE Port (HUB)'), ('port',)], ondelete={'non_uae': 'set default'})
    co_user_ids = fields.Many2many('res.users', 'esgs_pc_pic_rule_co_rel', 'rule_id', 'user_id', string='Additional PICs')
