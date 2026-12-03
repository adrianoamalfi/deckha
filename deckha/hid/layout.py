"""Physical layout of the D200X (as described by the reference projects)."""

KEY_COLS = 5
LCD_KEYS = 13  # square 196x196 keys, numbered row by row
WIDE_KEY = 13  # the wide window, bottom right (key address 2_3)
BUTTONS = 2  # plain buttons without display
DIALS = 3  # pressable rotary knobs

KEY_SIZE = (196, 196)
WIDE_SIZE = (458, 196)


def key_position(key: int) -> str:
    """Manifest address of a key: column_row."""
    if not 0 <= key <= WIDE_KEY:
        raise ValueError(f"LCD key {key} does not exist")
    row, col = divmod(key, KEY_COLS)
    return f"{col}_{row}"
