"""Fixed question text shared by the service and independent task checks."""
from sandbox.disclosure import disclose

DATE_QUESTION = "Which departure and return dates would you like for this trip?"


def date_question():
    return disclose(DATE_QUESTION)
