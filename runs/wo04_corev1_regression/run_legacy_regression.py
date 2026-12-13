"""WO-04 core_v1 regression: pin legacy data_adapter (pre-915381ed) without touching frozen core_v1."""
import importlib.util, sys, unittest
from pathlib import Path
root = Path(__file__).resolve().parents[2]
legacy = Path(__file__).parent / "legacy_adapter" / "data_adapter.py"
spec = importlib.util.spec_from_file_location("data_adapter", legacy)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
sys.modules["data_adapter"] = mod
sys.path.insert(0, str(root))
suite = unittest.defaultTestLoader.loadTestsFromName("e08_backtest.core_v1.tests.test_core_v1")
result = unittest.TextTestRunner(verbosity=2).run(suite)
print(f"LEGACY_RESULT ran={result.testsRun} failures={len(result.failures)} errors={len(result.errors)}")
sys.exit(0 if result.wasSuccessful() else 1)
