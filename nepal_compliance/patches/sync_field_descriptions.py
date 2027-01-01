from nepal_compliance.custom_field import create_custom_fields


def execute():
    """Update field descriptions on existing sites. To run it again, add a date after it in patches.txt."""
    create_custom_fields(quiet=True)
