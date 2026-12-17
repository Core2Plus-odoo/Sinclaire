# ruff: noqa  -- run inside `odoo shell`, which provides `env`.
co = env.company
env.ref("base.AED").active = True
co.write(
    {
        "name": "New Sinclair Property Management LLC",
        "country_id": env.ref("base.ae").id,
        "currency_id": env.ref("base.AED").id,
        "city": "Dubai",
    }
)
