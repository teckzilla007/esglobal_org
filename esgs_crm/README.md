# esgs_crm

Additive implementation of "ES Global Shipping - CRM Implementation -
Functional Specification" v1.0 (Zygos Solutions, September 2026) on top of
`custom_crm_sales`. Nothing in `custom_crm_sales` is changed or removed.

NOT YET INSTALLED OR RUN ANYWHERE. Written against the staging code at
custom_crm_sales 19.0.1.342.0; checked only for Python syntax, XML
well-formedness and that every field and button a view names exists.
Install on a development build first.

## Turning it on

1. Install the module.
2. Settings > Companies > E S Global Shipping LLC > Shipping CRM tab > tick
   "Shipping CRM Specification". The lead / opportunity tabs appear only for
   companies with this ticked.
3. Give users one of the seven "ESGS CRM: ..." groups.

## What it covers

| Spec section | Where |
|---|---|
| 4.1 Lead ID (LD-), date raised, status incl. Nurture, next follow-up, lead type | Lead > Lead Profile tab |
| 4.2 Company type, region, HQ, parent, existing / prior relationship, segment | Lead Profile tab; also on the company contact |
| 4.3 Department, decision role, preferred channel, contact status | Lead Profile tab; Contact Profile tab on a person |
| 4.4 Trade / route, calls total and per month, current agent, reason for change, contract / tender required | Lead Profile tab |
| 4.5 / 6.2 Revenue frequency, contract duration, annual value, margin %, weighted value | Lead Profile tab |
| 5 Qualification status / date / by / notes, nine disqualification reasons | Lead Profile tab; Mark Qualified / Disqualify buttons |
| 6.1 Opportunity ID (OPP-), status, type | Opportunity > Deal Profile tab |
| 6.2 Primary port, competitors, decision criteria / date, budget confirmed | Deal Profile tab |
| 6.3 Primary contact, decision maker, influencers, internal sponsor | Deal Profile tab |
| 6.4 Tender ref, type, submission date, result | Deal Profile tab |
| 6.5 Win / loss reason, actual close date, next steps | Deal Profile tab |
| 7.2 / 7.3 Opportunity Vessel and Opportunity Port lists | Ports & Vessels tab |
| 10 Contract / Agency Appointment (CT-), renewal reminder, auto-expiry | CRM > Accounts > Contracts |
| 11 Customer Onboarding (OB-) | CRM > Accounts > Customer Onboarding; Start Onboarding on a contract |
| 13 Account operational profile | Contact (company) > Account Profile tab |
| 15.1 Seven roles | Groups "ESGS CRM: ..." |
| 7.1 Scope notes and pricing basis per service | Two optional columns on the Service Required list |
| 8 Activity direction, no response, next action and due date | Activity pop-up, on leads and accounts |
| 12 Pipeline view: last communication, days in stage, ageing band, SLA status, escalation, weighted value | CRM > Reporting > Pipeline 360 (refreshed daily and on stage change) |
| 14 Account view: tier, contract status, days to renewal (Green >90d, Amber 30-90d, Red <30d), health, reviews, cross-sell count, turnover and competitor flags | CRM > Accounts > Account Dashboard |
| 15.2 Own accounts for Account Managers | Record rules on contracts and onboarding |

Ageing and no-contact thresholds are on the company's Shipping CRM tab
(defaults: amber from 7 days, red after 14; at risk after 3 quiet days,
breached after 7). The specification leaves the real values to be agreed.

Three view extensions hook into screens this module does not own, so they are
the likeliest place for an install error: the activity pop-up
(`mail.mail_activity_view_form_popup`, field `summary`), the Service Required
list on the lead form (`esg_service_requirement_ids` / `quantity`), and the
lead form header and button box.

## Deliberately not done (needs a decision or data that does not exist yet)

- Section 5.3 stages: the existing ~40 pipeline stages are untouched. Lead
  status and opportunity status are separate fields beside the stage.
- Section 9: quotation revisions already exist in custom_crm_sales.
- Section 12 and 14 are lists with filters, grouping and colour bands, not
  graphical dashboards.
- Section 14 rows fed by finance / operations: revenue vs target, call volume,
  margin, SLA compliance, complaints, overdue invoices, email non-response.
- Section 13 calculated health score (manual Green / Amber / Red for now).
- Section 15.2: hiding pricing from Operations and hiding activity notes from
  Finance. Senior Management gets read access to leads, untested against the
  many custom_crm_sales models the lead form touches.
- Spec principle 4 (no vessel-call detail on the opportunity) and one
  opportunity carrying several services: custom_crm_sales works the other way.
- Default currency: the spec says USD; values here use the company currency.
