# NS-015 - apps by role

Asked for by the client-side owner of the project: a simpler system, with each
role seeing its own work.

| Role | Property Acquisition | Property |
| --- | --- | --- |
| Sales / Brokerage Manager (business development) | Yes | No |
| Property Administrator, Finance | Yes | Yes |
| Property Manager, Facilities Manager, Leasing Director, CEO | Yes | Yes |
| Leasing Agent, Reservations Officer, Credit Controller | No | Yes |
| Leasing User with no other role | No | No |

Sales, Link Tracker, Dashboards and Apps are restricted to administrators.
They stay installed.

This changes what menus show, not what a user may read or write. Access rules
are untouched, so a link in a notification still opens its record.

A standard module that is upgraded can put its own menu groups back; the next
upgrade of `sinclaire_workspace` removes them again.
