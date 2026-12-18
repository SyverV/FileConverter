"""Starts File Converter from this folder, whatever the current folder is.

Files given on the command line (or dropped on a shortcut) are added to the list.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from file_converter.app import main  # noqa: E402

main()
