"""Registers the `requirement` marker and puts the application root on sys.path (written by Wingman)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "integration"))


def pytest_configure(config):
    config.addinivalue_line("markers", "requirement(*ids): the requirement ids this test verifies")
    config.addinivalue_line("markers", "criterion(req_id, n): the n-th acceptance criterion (1-based) this test checks")
