# ShopSense
Run `python3 server.py`, then open http://localhost:8081. For a ready-made grocery inventory demo, import `Kirana_Rashan_Demo.csv` from the Inventory page.

Create an account to start an empty workspace. Inventory and bookkeeping entries persist in SQLite (`data/shopsense.db`), scoped to the signed-in user. Passwords are hashed with scrypt; sessions use HttpOnly, SameSite cookies. Data and secrets are excluded from Git.

Features: signup/login/logout, editable business profile, account email and shop details, PNG/JPEG/WebP logo storage and branded offer/email assets, inventory and sales, stock alerts, CSV import/export, English/Hindi/Marathi promotion templates, customer khata, supplier restock drafts, email campaigns, and a manual payments/expenses/withdrawals ledger.

The ledger records entered transactions; it does not connect to banks or transfer money. Promotions use templates, not a language model. The local development server binds to localhost. Vercel serves the production site over HTTPS and production sessions default to Secure cookies. Login attempts are throttled per account and IP, with limits stored in the configured database. Remaining production hardening includes email verification, account recovery, and tested database backups. No native/mobile download package exists yet.

## Vercel deployment preparation

The repository includes a Python API function and serves the frontend from `dist`. Import this repository into Vercel with the ShopSense directory as the project root. Connect a managed PostgreSQL database and set its connection string as `DATABASE_URL` (or `POSTGRES_URL`); local SQLite is for development only and is not persistent on Vercel. Set `SHOPSENSE_COOKIE_SECURE=true`. To enable campaigns, configure `SHOPSENSE_GMAIL_USER` and `SHOPSENSE_GMAIL_APP_PASSWORD` as encrypted Vercel environment variables. Never import `.env` or the local `data/` directory. Before inviting real merchants, replace the preview Terms and Privacy notice with the service operator, support contact, hosted-data retention and deletion details.

## Verification
Install the Python quality tool with `python3 -m pip install -r requirements-dev.txt`. Then run `ruff check server.py 'api/[path].py' configure_email.py tests/test_api.py tests/test_accessibility.py` and `ruff format --check server.py 'api/[path].py' configure_email.py tests/test_api.py tests/test_accessibility.py`, followed by `python3 tests/test_api.py`, `python3 tests/test_accessibility.py`, `node tests/test_stock.cjs`, `node tests/test_csv_import.mjs`, `node tests/test_ledger_summary.mjs`, and `node --input-type=module --check < dist/app.js`. GitHub Actions runs the same checks on pushes and pull requests to `main`.

API regression tests use a temporary database and check signup/login/logout, onboarding persistence, account isolation, inventory validation, decimal ledger values, and malformed requests. Eight stock-rule boundary cases cover expiry, stockouts, low stock, overstock and healthy stock.

Browser verification completed for signup, tutorial, inventory creation and decrement, English/Hindi promotions, copying, CSV and SVG downloads, payment records, chart updates and refresh persistence. Export contents were checked. No JavaScript errors appeared during those flows.

Remaining scope limits: no live payment provider, no AI model integration, and no password recovery. Inventory writes replace the account inventory list; concurrent editing from multiple devices is not yet supported. Update the pre-launch Terms and Privacy drafts with the service operator, support contact, retention, and deletion process before inviting real merchants.

## Indian retail workflows
Customer khata records credit and partial repayments. Repayments are capped at the balance and atomically create a ledger payment. Overdue calculations allocate repayments to the oldest credit first. A distinct customer name/reference is required for each person.

Payment method tags (Cash/UPI/Card/Bank) and date-filtered daily hisaab CSV exports are manual records, not bank-confirmed transactions. Existing untagged records display as unspecified.

Supplier directory, coverage-based restock estimates, copyable order drafts, and English/Hindi/Marathi promotion templates with occasion selection are available. No orders or reminder messages are sent automatically. Restock estimates exclude expired inventory and use entered daily sales averages and recorded unit costs.


## Gmail campaign setup
The server reads `shopsense/.env` on startup. Run `python3 configure_email.py` to enter a newly generated Gmail app password through a hidden prompt. The setup command writes the value to the Git-ignored `.env` file with owner-only permissions. Revoke the app password exposed in chat first. Restart `python3 server.py` after setup. Existing environment variables take precedence. Email is sent by SMTP over SSL; use the app's final confirmation to send. Never add credentials to source files or commit `.env`.
