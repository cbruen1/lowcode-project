# This file makes the tests folder a package, so `python -m unittest -v` (run from the project
# folder) finds the tests in it. unittest runs the unittest-style tests (tests/test_constraints.py);
# pytest runs every test, unittest-style and pytest-style.
#
# Some test files import helpers with `from conftest import ...`. pytest finds those through the
# `pythonpath = . tests` line in pytest.ini; the two lines below do the same for unittest.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
