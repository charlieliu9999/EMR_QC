"""允许 python -m emr_qc 直接运行。"""
import sys
from .cli import main

sys.exit(main())
