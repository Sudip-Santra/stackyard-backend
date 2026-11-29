"""The fixed 5x5 floor: columns A–E, rows 1–5, A1 is the transfer point."""

COLUMNS = ("A", "B", "C", "D", "E")
ROWS = (1, 2, 3, 4, 5)
TRANSFER_POINT = "A1"

ALL_CODES = tuple(f"{c}{r}" for r in ROWS for c in COLUMNS)
STORAGE_CODES = tuple(code for code in ALL_CODES if code != TRANSFER_POINT)
STORAGE_CAPACITY = len(STORAGE_CODES)  # 24


def sort_key(code: str) -> tuple[int, int]:
    """Row-major order: A1, B1 … E1, A2 …"""
    return int(code[1:]), COLUMNS.index(code[0])
