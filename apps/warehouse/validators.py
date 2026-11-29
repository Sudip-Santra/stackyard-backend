"""Field rules for loading a pallet (mirrors the frontend's form validation)."""

import re

PALLET_NUMBER_RE = re.compile(r"^[A-Z0-9-]{3,32}$")
BARCODE_RE = re.compile(r"^[A-Za-z0-9]{6,32}$")
MAX_QUANTITY = 100_000
MAX_PRODUCT_LENGTH = 120
