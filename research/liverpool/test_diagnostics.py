"""Offline tests: no hardware access or workload generation."""
import unittest
from diagnostics import compare, rate


def sample(t, cpu, rx, tx, irq):
    return {"time": t, "cpus": {"cpu1": cpu},
            "packets": {"rx": rx, "tx": tx}, "irq": irq}


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.old = sample(10, [0]*8, 0, 0, 0)

    def test_normal(self):
        result = compare(self.old, sample(15, [70,0,20,400,0,0,10,0], 20,19,40))
        self.assertEqual(result["diagnostic_alerts"], [])
        self.assertFalse(result["production_enabled"])

    def test_liverpool_pattern(self):
        result = compare(self.old, sample(15, [0,0,0,5,0,0,495,0], 70,70,17950))
        self.assertEqual(result["irq_per_second"], 3590)
        self.assertEqual(result["cpu_per_core"]["cpu1"]["softirq_percent"], 99)
        self.assertEqual({a["code"] for a in result["diagnostic_alerts"]},
                         {"HIGH_CORE_SOFTIRQ", "HIGH_IRQ_PACKET_RATIO"})
        self.assertFalse(result["production_enabled"])

    def test_missing_irq(self):
        result = compare(self.old, sample(15, [0,0,0,500,0,0,0,0], 20,19,None))
        self.assertIsNone(result["irq_per_second"])
        self.assertIsNone(result["irq_packet_ratio"])

    def test_zero_packets(self):
        result = compare(self.old, sample(15, [0,0,0,500,0,0,0,0], 0,0,10000))
        self.assertIsNone(result["irq_packet_ratio"])

    def test_counter_reset(self):
        self.assertIsNone(rate(100, 1, 5))
        self.assertIsNone(rate(1, 2, 0))

    def test_cpu_counter_reset(self):
        old = sample(10, [100]*8, 0,0,0)
        new = sample(15, [1]*8, 0,0,0)
        self.assertEqual(compare(old,new)["cpu_per_core"], {})


if __name__ == "__main__":
    unittest.main()
