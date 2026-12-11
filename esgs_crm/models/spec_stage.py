"""Section 5.3 opportunity stages, beside the existing pipeline stage.

The company pipeline keeps its own stages (KYC, advance, job linkage ...). This
adds the specification's eight commercial stages as a second field with its
default probabilities, so reports can use either. It replaces nothing.
"""
from odoo import api, fields, models

SALES_STAGE = [
    ('qualification', 'Qualification'), ('needs_analysis', 'Needs Analysis'),
    ('proposal', 'Proposal / Quotation Sent'), ('negotiation', 'Negotiation'),
    ('tender_submitted', 'Tender Submitted'), ('verbal', 'Verbal Commitment'),
    ('won', 'Won'), ('lost', 'Lost'),
]
SALES_STAGE_PROBABILITY = {
    'qualification': 20, 'needs_analysis': 30, 'proposal': 40, 'negotiation': 60,
    'tender_submitted': 50, 'verbal': 80, 'won': 100, 'lost': 0,
}


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    esgs_sales_stage = fields.Selection(
        SALES_STAGE, string='Sales Cycle Stage', tracking=True, copy=False,
        help='Commercial stage as defined in the CRM specification (section 5.3).')
    esgs_enquiry_requirement_ids = fields.Many2many(
        'esg.crm.service.requirement', compute='_compute_esgs_enquiry_requirement_ids',
        string='Services in this Enquiry',
        help='Service lines of this deal and of the related deals raised from the same enquiry.')

    def _compute_esgs_enquiry_requirement_ids(self):
        for lead in self:
            deals = lead | lead.esg_related_deal_ids
            lead.esgs_enquiry_requirement_ids = deals.mapped('esg_service_requirement_ids')

    @api.onchange('esgs_sales_stage')
    def _onchange_esgs_sales_stage(self):
        stage = self.esgs_sales_stage
        if not stage:
            return
        if stage in ('won', 'lost'):
            self.esgs_opp_status = stage
            if not self.esgs_actual_close_date:
                self.esgs_actual_close_date = fields.Date.context_today(self)
        elif self.esgs_opp_status in ('won', 'lost'):
            self.esgs_opp_status = 'open'

    def _esgs_assign_refs(self):
        res = super()._esgs_assign_refs()
        for lead in self:
            if lead.type == 'opportunity' and lead.esgs_opp_ref and not lead.esgs_sales_stage \
                    and (lead.company_id or self.env.company).esgs_crm_enabled:
                super(CrmLead, lead).write({'esgs_sales_stage': 'qualification'})
        return res
