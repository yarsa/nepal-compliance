from nepal_compliance.minimum_wage import set_default_minimum_wage


def execute():
    """Fill the minimum wage on sites whose settings were saved before the fields existed."""
    set_default_minimum_wage()
