# Data dictionary (core layer)

| Table | Column | Type | Description |
|---|---|---|---|
| branches | branch_id | varchar | Branch code (BR01…) |
| | branch_name, city, region | varchar | Branch location |
| customers | customer_id | varchar | CRM customer ID |
| | segment | varchar | Retail / SME / VIP |
| | age_group | varchar | 18-24 … 65+, Unknown when birth date is missing |
| | home_branch_id | varchar | Branch that serves the customer |
| | registration_date | date | Date the customer was onboarded |
| accounts | account_id, customer_id | varchar | Account and owner |
| | product_type | varchar | Current / Card / Deposit |
| | currency | char(3) | AZN / USD / EUR |
| | balance | numeric | Current balance in the account currency |
| loans | loan_id | varchar | Contract number |
| | product | varchar | Consumer, Credit card, Auto, Mortgage, SME |
| | principal_amount / principal_azn | numeric | Disbursed amount in contract currency / AZN |
| | interest_rate | numeric | Annual rate, % |
| | rate_imputed | boolean | True if the rate was filled with the product median |
| | status | varchar | Active / Closed / Default |
| loan_balances | snapshot_date | date | Month-end date |
| | outstanding_azn | numeric | Outstanding principal in AZN |
| | days_past_due, dpd_bucket | int, varchar | Arrears in days and bucket |
| transactions | txn_id, account_id | varchar | Transaction and account |
| | txn_type | varchar | POS, ATM, Transfer, Payment, Deposit |
| | channel | varchar | Mobile, Internet, Branch, ATM |
| | amount / amount_azn | numeric | Amount in account currency / AZN |
| fx_rates | rate_month, currency, rate_azn | date, char, numeric | CBAR official month-end rate |
