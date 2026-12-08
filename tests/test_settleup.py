import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from settleup.cli import main
from settleup.ledger import LedgerError, compute, parse_split, read_expenses, settle, split_exactly
from settleup.money import MoneyError, decimals_for, format_amount, parse_amount


class MoneyTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_amount("12.5"), 1250)
        self.assertEqual(parse_amount("1,234.50"), 123450)
        self.assertEqual(parse_amount("$ 9"), 900)
        self.assertEqual(parse_amount("EUR 4.20"), 420)
        self.assertEqual(parse_amount("1500", 0), 1500)
        self.assertEqual(parse_amount("1.250", 3), 1250)
        self.assertEqual(parse_amount("0.1") + parse_amount("0.2"), parse_amount("0.3"))  # no float drift

    def test_parse_rejects(self):
        for bad in ("", "abc", "-5", "0", "1.234", "NaN", "inf"):
            with self.assertRaises(MoneyError, msg=bad):
                parse_amount(bad)
        with self.assertRaises(MoneyError):
            parse_amount("10.5", 0)

    def test_format_and_currency(self):
        self.assertEqual(format_amount(123450), "1,234.50")
        self.assertEqual(format_amount(-5), "-0.05")
        self.assertEqual(format_amount(1500, 0), "1,500")
        self.assertEqual((decimals_for("jpy"), decimals_for("KWD"), decimals_for("EUR"), decimals_for("")), (0, 3, 2, 2))


class SplitTests(unittest.TestCase):
    def test_exact_with_remainder(self):
        shares = split_exactly(100, [("a", 1), ("b", 1), ("c", 1)])
        self.assertEqual(sum(shares.values()), 100)
        self.assertEqual(sorted(shares.values()), [33, 33, 34])

    def test_weights(self):
        self.assertEqual(split_exactly(1000, [("a", 2), ("b", 1), ("c", 1)]), {"a": 500, "b": 250, "c": 250})

    def test_never_loses_cents(self):
        rng = random.Random(3)
        for _ in range(200):
            amount = rng.randint(1, 100000)
            weights = [(f"p{i}", rng.randint(1, 5)) for i in range(rng.randint(1, 7))]
            self.assertEqual(sum(split_exactly(amount, weights).values()), amount)

    def test_parse_split(self):
        self.assertIsNone(parse_split("", 2))
        self.assertIsNone(parse_split("ALL", 2))
        self.assertEqual(parse_split("a; b:3", 2), (("a", 1), ("b", 3)))
        for bad in ("a;a", "a:x", "a:0", ";;"):
            with self.assertRaises(LedgerError, msg=bad):
                parse_split(bad, 2)


class LedgerTests(unittest.TestCase):
    def ledger(self, text, decimals=2):
        return compute(read_expenses(text, decimals))

    def test_simple_dinner(self):
        r = self.ledger("paid_by,amount\nAsha,90\nRavi,0.30\n")
        self.assertEqual(r.balances["Asha"].net, 4485)
        self.assertEqual(r.balances["Ravi"].net, -4485)
        self.assertEqual([(t.payer, t.payee, t.amount) for t in r.transfers], [("Ravi", "Asha", 4485)])

    def test_everyone_includes_people_only_in_splits(self):
        r = self.ledger("paid_by,amount,split\nAsha,30,Asha;Ravi;Meera\n")
        self.assertEqual(set(r.balances), {"Asha", "Ravi", "Meera"})
        self.assertEqual(r.balances["Asha"].net, 2000)

    def test_case_insensitive_names(self):
        r = self.ledger("paid_by,amount,split\nasha,10,ASHA;ravi\nRavi,10,asha;Ravi\n")
        self.assertEqual(set(r.balances), {"asha", "ravi"})
        self.assertEqual(r.transfers, [])

    def test_payment_settles_without_counting_as_spend(self):
        text = "paid_by,amount,split,type\nAsha,100,all,\nRavi,50,Asha,payment\n"
        r = self.ledger(text)
        self.assertEqual(r.total_spent, 10000)
        self.assertEqual(r.balances["Ravi"].net, 0)
        self.assertEqual(r.balances["Asha"].net, 0)
        self.assertEqual(r.transfers, [])

    def test_payment_needs_one_recipient(self):
        with self.assertRaises(LedgerError):
            read_expenses("paid_by,amount,split,type\nA,5,all,payment\n")
        with self.assertRaises(LedgerError):
            read_expenses("paid_by,amount,split,type\nA,5,B,refund\n")

    def test_bad_csv(self):
        for bad in ("", "name,amount\nA,5\n", "paid_by,amount\n", "paid_by,amount\n,5\n", "paid_by,amount\nA,x\n"):
            with self.assertRaises(LedgerError, msg=bad):
                read_expenses(bad)

    def test_settlement_properties(self):
        rng = random.Random(11)
        for _ in range(100):
            n = rng.randint(2, 8)
            nets = {f"p{i}": rng.randint(-5000, 5000) for i in range(n - 1)}
            nets[f"p{n - 1}"] = -sum(nets.values())
            transfers = settle(nets)
            self.assertLessEqual(len(transfers), n - 1)
            after = dict(nets)
            for t in transfers:
                self.assertGreater(t.amount, 0)
                after[t.payer] += t.amount
                after[t.payee] -= t.amount
            self.assertTrue(all(v == 0 for v in after.values()))

    def test_balances_always_sum_to_zero(self):
        r = self.ledger(
            "paid_by,amount,split\nA,100.01,all\nB,33.33,A;C\nC,7.77,B:3;C:2\nA,50,all\n"
        )
        self.assertEqual(sum(b.net for b in r.balances.values()), 0)
        self.assertEqual(sum(b.paid for b in r.balances.values()), sum(b.owed for b in r.balances.values()))


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.csv = Path(self.tmp.name) / "e.csv"
        self.csv.write_text("paid_by,amount,split\nAsha,3000,all\nRavi,600,Ravi;Meera\n", encoding="utf-8")

    def test_table(self):
        code, out, _ = self.run_cli(str(self.csv), "--currency", "INR")
        self.assertEqual(code, 0)
        self.assertIn("Total spent: 3,600.00 INR", out)
        self.assertIn("pays Asha", out)

    def test_json_and_zero_decimal_currency(self):
        code, out, _ = self.run_cli(str(self.csv), "--currency", "JPY", "--format", "json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["total_spent"], "3,600")
        self.assertEqual(
            sorted((t["from"], t["to"], t["amount"]) for t in data["transfers"]),
            [("Meera", "Asha", "1,300"), ("Ravi", "Asha", "700")],
        )
        self.assertEqual(data["decimals"], 0)

    def test_all_settled_message(self):
        self.csv.write_text("paid_by,amount,split\nAsha,10,Asha\n", encoding="utf-8")
        code, out, _ = self.run_cli(str(self.csv))
        self.assertIn("All settled", out)

    def test_errors(self):
        self.assertEqual(self.run_cli(str(Path(self.tmp.name) / "nope.csv"))[0], 2)
        self.csv.write_text("paid_by,amount\nA,1.234\n", encoding="utf-8")
        code, _, err = self.run_cli(str(self.csv))
        self.assertEqual(code, 2)
        self.assertIn("decimal places", err)
        self.assertEqual(self.run_cli(str(self.csv), "--decimals", "9")[0], 2)


if __name__ == "__main__":
    unittest.main()
