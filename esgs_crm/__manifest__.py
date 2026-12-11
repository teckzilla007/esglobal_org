{
    'name': 'ES Global Shipping - CRM (Functional Specification)',
    'summary': 'Lead status and qualification, opportunity detail, contract / agency '
               'appointment, customer onboarding and the account operational profile',
    'description': 'Implements the additive parts of "ES Global Shipping CRM Implementation - '
                   'Functional Specification" v1.0 (Zygos Solutions, Sept 2026): sections '
                   '4, 5, 6, 7.2, 7.3, 10, 11, 13 and the roles of section 15.',
    'version': '19.0.1.2.0',
    'category': 'Sales/CRM',
    'author': 'Teckzilla',
    'license': 'LGPL-3',
    'depends': ['custom_crm_sales', 'account'],
    'data': [
        'security/esgs_security.xml',
        'security/ir.model.access.csv',
        'data/esgs_data.xml',
        'views/contract_views.xml',
        'views/onboarding_views.xml',
        'views/crm_lead_views.xml',
        'views/res_partner_views.xml',
        'views/res_company_views.xml',
        'views/menus.xml',
        'views/dashboard_views.xml',
        'data/esgs_cron.xml',
        'views/account_health_views.xml',
    ],
    'installable': True,
    'application': False,
}
