"""
Settings are split by environment:

    base.py  - shared by every environment
    dev.py   - local development (DEBUG on, console email)
    test.py  - used by the test suite
    prod.py  - production (secure cookies, HTTPS, real SMTP)

Pick one with the DJANGO_SETTINGS_MODULE environment variable.
"""
