from odoo import fields, models


class EsgsOpportunityVessel(models.Model):
    """Section 7.2: one row per vessel or vessel type on a lead / opportunity."""
    _name = 'esgs.opportunity.vessel'
    _description = 'Opportunity Vessel'
    _order = 'sequence, id'

    lead_id = fields.Many2one('crm.lead', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    vessel_type_id = fields.Many2one('esg.vessel.type', string='Vessel Type', required=True)
    anchor_id = fields.Many2one(
        'esg.job.anchor', string='Named Vessel', domain=[('kind', '=', 'vessel')],
        help='Optional: a specific vessel from the vessel master.')
    estimated_calls = fields.Integer(string='Estimated Calls')


class EsgsOpportunityPort(models.Model):
    """Section 7.3: one row per port or location in scope."""
    _name = 'esgs.opportunity.port'
    _description = 'Opportunity Port'
    _order = 'sequence, id'

    lead_id = fields.Many2one('crm.lead', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    port_id = fields.Many2one('esg.port', string='Port', required=True)
    country_id = fields.Many2one(related='port_id.country_id', string='Country', store=True)
    role = fields.Selection(
        [('primary', 'Primary Port'), ('additional', 'Additional Port'),
         ('occasional', 'Occasional Call')], default='additional')
    local_agent_available = fields.Boolean(
        string='Local Agent Available',
        help='Whether the company has existing network coverage at this port.')
    estimated_calls = fields.Integer(string='Estimated Calls')

    _unique_port = models.Constraint(
        'UNIQUE(lead_id, port_id)', 'This port is already listed on the record.')
