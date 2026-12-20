"""kalshi shards v1 — lectura del saldo por shard (solo lectura)."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import revisar_shards as R  # noqa: E402


class Shards(unittest.TestCase):
    def test_dinero_prefiere_dolares(self):
        self.assertEqual(R.dinero({"balance_dollars": "12.34", "balance": 999}, "balance"), 12.34)
        self.assertEqual(R.dinero({"balance": 6985}, "balance"), 69.85)
        self.assertEqual(R.dinero({"balance": "11.0590"}, "balance"), 11.059)   # subaccounts/balances real (20-dic)
        self.assertIsNone(R.dinero({}, "balance"))

    def test_filas_y_veredicto(self):
        d = {"subaccount_balances": [{"exchange_index": 2, "subaccount": 0, "balance": 850},
                                     {"exchange_index": 0, "subaccount": 0, "balance_dollars": "61.35"}]}
        f = R.filas_shards(d)
        self.assertEqual(f, [(0, 0, 61.35), (2, 0, 8.5)])
        self.assertIn("⚠️", R.veredicto(f, 2))
        self.assertIn("✅", R.veredicto(f, 0))
        self.assertIn("No hay saldo", R.veredicto(f, 5))


class Transferir(unittest.TestCase):
    def test_cuerpo_centicents(self):
        import transferir_shard as T
        c = T.cuerpo(58.0)
        self.assertEqual((c["amount"], c["source_exchange_shard"], c["destination_exchange_shard"]), (580000, 0, 2))
        self.assertEqual((c["source"], c["destination"]), ("event_contract", "event_contract"))
        self.assertEqual(T.centicents(0.01), 100)


if __name__ == "__main__":
    unittest.main()
