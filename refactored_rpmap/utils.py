from pddl.logic.terms import Variable
from pddl.logic.base import And, Not
import itertools
from typing import Sequence


def create_valuations(objects, variables: Sequence[Variable]):
    assignment = {}
    for var in variables:
        assignment[var.name] = [o for o in objects if o.type_tags == var.type_tags]
    return itertools.product(*assignment.values())

def cleaned_not(arg):
    return arg.argument if isinstance(arg, Not) else Not(arg)

def create_and(operands):
    and_ = And(*[])
    and_._operands = operands
    return and_