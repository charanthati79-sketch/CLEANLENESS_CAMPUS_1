import logging

# Library best practice: stay silent unless the application configures logging.
logging.getLogger(__name__).addHandler(logging.NullHandler())
