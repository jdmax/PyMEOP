'''Fit settings read from config.yaml, shared by the DAQ and the data browser.

Kept apart from scanfit.py so the browser can read them without scipy, and
from the GUI so it needs no Qt.
'''

import logging

# Both probe peaks get one gaussian sigma and, for Voigt, one Lorentzian gamma,
# unless equal_peak_widths in the config says false
DEFAULT_EQUAL_WIDTHS = True


def equal_widths_setting(settings):
    '''Whether the two peaks share one width, from equal_peak_widths in the
    config's settings.

    Only a YAML boolean is taken. Anything else, a string such as 'false'
    included, logs a warning and gives the default, as bool('false') is True.

    Args:
        settings: The config's settings dict, or None
    Returns:
        True for equal widths, False to fit each peak its own
    '''

    raw = (settings or {}).get('equal_peak_widths', DEFAULT_EQUAL_WIDTHS)
    if isinstance(raw, bool):
        return raw
    logging.warning(f'equal_peak_widths {raw!r} is not true or false, '
                    f'using {str(DEFAULT_EQUAL_WIDTHS).lower()}.')
    return DEFAULT_EQUAL_WIDTHS
