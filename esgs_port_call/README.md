# esgs_port_call

Port call lifecycle for E S Global Shipping, from the client's process map
"ESGS Port Call Lifecycle" v1.3, stages 1 to 10.

## What is in

| Stage | Built |
|---|---|
| 1 Enquiry | Port call record (PC/yyyy/nnnnn), category (Special Project / Named Client / Non-UAE / Port), PIC assigned by rule and notified, mailbox intake through `message_new` |
| 2-3 PDA | PIC drafts lines without the Agency Fee; DA Team adds the fee, finalises, marks sent |
| 4 Funds | Receipts with bank reference; status (Awaited / Part / Received) visible to all, amounts to DA Team only |
| 5 Operations | Daily activity log, service entries, additional services flag, six report drafts (Arrival, Berthing, Cargo Progress, Daily 0800, Daily 1800, Client Sailing) that a person reviews and sends |
| 6 Sailing DA | Compiled from the PDA plus additional services; marked sent |
| 7 Invoices | Per line: invoice expected / received / reference / vendor bill / last follow-up; FDA blocked while any is outstanding |
| 8-9 FDA and review | FDA compiled, sent to the PIC for a review with no FDA amounts and no Agency Fee; PIC confirms or returns observations |
| 10 | FDA marked sent; ePromis job card CSV attached to the port call |

## Left out on purpose

* All DGM / management approval steps (PDA, Sailing DA, FDA). Decided for a later release.
* A live ePromis connection. The export is a CSV; the column layout must be agreed with the client.
* Automatic sending of reports or DAs to the customer.

## Set up after install

1. Put users in the Port Calls groups (Coordinator, Operations Executive, PIC, DA Team, Management).
2. Port Calls > Configuration > PIC Rules: one rule per port group, one for Special Project / Named Client.
3. Tick Named Client on the customers concerned (Contacts > Port Calls tab).
4. For mailbox intake, create a mail alias pointing at the Port Call model.

## Not tested

Only compiled and XML-parsed, with a script checking that every view field and button exists in
the Python. It has not been installed on an Odoo database. Points most likely to need a fix at install:
the QWeb report layout, the kanban card, and the group lookup `all_user_ids`.
