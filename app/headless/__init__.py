"""Qt-free access to RimSort's mod metadata, sorting and mod list checks.

Everything in this package runs without a Qt application or display, so it can
back the command line interface, scripts and other front ends that cannot drive
the GUI. Modules here must not import PySide6, directly or through the modules
they use; ``tests/headless/test_qt_free.py`` enforces that.
"""
