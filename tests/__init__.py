"""Tests for Unpacked. They use only the made-up demo package, never real data.

Run from the program folder:   py -m unittest discover -s tests -t .

The data folder is pointed at a temporary folder before any app module is imported,
so the tests never touch data/.
"""
import atexit
import os
import shutil
import tempfile

_TMP = tempfile.mkdtemp(prefix="unpacked-tests-")
os.environ["DDV_DATA_DIR"] = os.path.join(_TMP, "data")
os.environ.pop("DDV_GUI", None)
atexit.register(shutil.rmtree, _TMP, True)
TMP = _TMP
