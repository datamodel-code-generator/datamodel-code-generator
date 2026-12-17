"""The command line: held to the rule like every other module, so each import of the root is a finding."""

import datamodel_code_generator
from datamodel_code_generator import Error
from datamodel_code_generator.__main__ import run as again

from . import shadowed


def run():
    return datamodel_code_generator.Error, Error, again, shadowed
