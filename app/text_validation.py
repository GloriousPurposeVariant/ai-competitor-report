def safe_text(value: str) -> str:
    """PostgreSQL text/JSONB require valid UTF-8 without null characters."""
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ValueError("Use valid UTF-8 text") from None
    if "\x00" in value:
        raise ValueError("Null characters are not supported")
    return value
