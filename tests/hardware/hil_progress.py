"""Optional process-local progress sink. Only fixed labels and validated outcomes belong here."""

sink = None


def emit(text, kind="step"):
    if sink:
        try:
            sink(kind, text)
        except OSError:
            # Losing a viewer must never interrupt a device operation or restoration.
            pass
