# Sinclair demo kit

Odoo 19 with the C2P property modules (main + PRs #49-#52), invented sample data, one user per role,
and the records the run sheet uses. Needs Docker with the compose plugin, and outbound internet.

    git clone -b demo-2026-12-18 https://github.com/Core2Plus-odoo/Sinclaire.git
    cd Sinclaire/deploy/sinclair-demo
    DEMO_PASSWORD='choose-one' sh deploy.sh      # about 5 minutes; prints the https link

- The link is a temporary trycloudflare.com address; it changes if the tunnel restarts.
  `docker compose logs tunnel | grep trycloudflare` shows the current one.
- Logins: bd, finance, ceo, admin.pm, leasing, leasing.manager, accounts, and `admin`, all with DEMO_PASSWORD.
  Give the client the role logins only.
- Tear down after the demo: `docker compose down -v`.
