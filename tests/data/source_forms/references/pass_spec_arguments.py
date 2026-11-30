"""A pass table whose PassSpec calls give the name and the when by position, by keyword, or not at all."""


def step(parser, state):
    """Stand for the run of every pass."""


def PassSpec(name, run, when=None):
    """Stand for the pass declaration the tables module builds."""


PIPELINE = (
    PassSpec("by_position", step, lambda self, _: self.option_by_position),
    PassSpec(name="by_keyword", run=step, when=lambda self, _: self.option_by_keyword),
    PassSpec("name_by_position", step, when=lambda self, _: self.option_name_by_position),
    PassSpec("no_when", step),
)
