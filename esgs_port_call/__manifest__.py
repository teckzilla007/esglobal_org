{
    'name': 'ES Global Shipping - Port Call Lifecycle',
    'summary': 'Port call record, PIC assignment, PDA / Sailing DA / FDA with the agency fee '
               'restricted, funds, operational entries and report drafts, vendor and port '
               'invoice tracking, controlled operations review, ePromis export',
    'description': 'Implements "ESGS Port Call Lifecycle - Cross-Functional Process Map" v1.3, '
                   'stages 1 to 10, without the DGM approval steps (left for a later release).',
    'version': '19.0.1.2.0',
    'category': 'Sales/CRM',
    'author': 'Teckzilla',
    'license': 'LGPL-3',
    'depends': ['custom_crm_sales', 'account', 'mail'],
    'data': [
        'security/port_call_security.xml',
        'security/ir.model.access.csv',
        'data/port_call_data.xml',
        'report/da_report.xml',
        'views/port_call_views.xml',
        'views/port_call_config_views.xml',
        'views/menus.xml',
        'views/tariff_views.xml',
        'data/tariff_data.xml',
        'data/tariff_data_2.xml',
        'views/approval_views.xml',
    ],
    'installable': True,
    'application': False,
}
