# settleup

[![CI](https://github.com/dhruvbharti6060/settleup/actions/workflows/ci.yml/badge.svg)](https://github.com/dhruvbharti6060/settleup/actions/workflows/ci.yml)

"Who owes whom?" - for roommates, trips, couples, office lunches and family events. Keep a simple list of who
paid what, and settleup tells everyone exactly how much they owe and gives the **fewest payments** needed to
settle up. No app, no sign-up, no ads, works offline, your data stays in a file you own.

- **Exact to the cent**: money is handled in integer minor units, so there is no floating-point drift and
  shares always add up to the total (a 100.00 bill among three people is 33.33 / 33.33 / 33.34).
- **Any currency**: INR, EUR, USD... zero-decimal currencies (JPY, KRW, VND) and three-decimal ones (KWD, BHD) are handled.
- **Unequal splits**: split among a subset, or by weights ("Dad pays double share").
- **Repayments**: record "Meera paid Asha back" without counting it as spending.

Zero dependencies, Python 3.10+.

## Install

```bash
pip install git+https://github.com/dhruvbharti6060/settleup.git
```

## Use

Keep expenses in a CSV (a spreadsheet export works). Required columns: `paid_by`, `amount`. Optional: `date`,
`description`, `split`, `type`.

```csv
date,description,paid_by,amount,split,type
2026-12-01,Villa (3 nights),Asha,15000,all,
2026-12-01,Scooter rental,Ravi,2400,Ravi;Meera,
2026-12-02,Dinner at the beach shack,Meera,3600,all,
2026-12-03,Taxi to airport,Ravi,1800,Asha:2;Ravi:1;Meera:1,
2026-12-04,Meera pays Asha back,Meera,2000,Asha,payment
```

```console
$ settleup goa-trip.csv --currency INR
Total spent: 24,050.50 INR

Person          Paid         Share       Balance
Asha       16,250.50      9,516.84     +6,733.66
Meera       5,600.00      8,266.83     -2,666.83
Ravi        4,200.00      8,266.83     -4,066.83

To settle up:
  Ravi pays Asha 4,066.83 INR
  Meera pays Asha 2,666.83 INR
```

### The `split` column

| Value | Meaning |
| --- | --- |
| *(empty)* or `all` | everyone who appears anywhere in the file, equally |
| `Ravi;Meera` | only those people, equally |
| `Asha:2;Ravi:1;Meera:1` | weighted shares (whole numbers) |

Names are case-insensitive. `type` is `expense` (default) or `payment` - a payment is "`paid_by` handed money to
the single person in `split`" and reduces what is owed instead of counting as spending.

### Options

`--currency CODE` (sets decimals and labels amounts), `--decimals N` (override), `--format table|json`,
`-` as the file reads stdin. Exit codes: `0` ok, `2` bad input (with a line number).

## How it works

Each expense is split by weight using the largest-remainder method so no cent is lost; leftover cents go to the
people with the biggest fractional remainder (ties broken alphabetically). Net balances then settle greedily: the
person owed the most is paid by the person who owes the most. That needs at most (people - 1) payments. Finding the
true minimum is NP-hard, but the greedy result is what people use in practice.

## Limitations

- One currency per file - convert foreign-currency receipts yourself first.
- Settlement is a suggestion; it doesn't move money.

## Development

```bash
pip install -e .
python -m unittest discover -s tests -v
```

## License

MIT
