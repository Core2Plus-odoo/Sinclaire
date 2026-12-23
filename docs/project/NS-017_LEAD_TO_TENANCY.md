# NS-017. A tenant enquiry becomes a tenancy

Raised on 23 December 2026: CRM leads and tenancies were not connected. The unit
asked about was words in a lead's title and the tenant was typed in again.

- A CRM opportunity carries a **Unit**.
- **Create Tenancy** drafts the tenancy with the tenant (the contact is created
  from the lead if there is none), unit and rent. Dates are a one-year starting
  point to edit. Every signing and activation check still applies.
- The lead and tenancy open each other; notes and files stay on the lead.
- A unit counts its open enquiries: live leads with no tenancy yet.

`c2p_property_lease` now depends on `crm`. This covers the hand-over step of
BR-037 only; the Tenant Information Form and the CRM stage set (BR-033) are not
part of it.
