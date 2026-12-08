import pddl.core
from pddl.exceptions import PDDLValidationError
import pddl.logic
from ..parsing_utils import *
from ...utils import cleaned_not
from pddl.action import Action
from pddl.formatter import (
    print_constants,
    print_function_skeleton,
    print_types_or_functions_with_parents,
    remove_empty_lines,
    sort_and_print_collection,
)
from pddl.helpers.base import _typed_parameters
from pddl.logic.predicates import Predicate
from pddl.logic.terms import Variable, Constant
from pddl.parser import domain, GRAMMAR_FILE
from pddl._validation import Types, TypeChecker
from textwrap import indent
from .anc_eff import atomic_formula_term, get_constants, get_vars_only, modl, RML, SeparatedRMLTerm, NOT_MODL, get_vars_names
import warnings

# ----- TRANSFORMER FUNCTIONS -----

def constant(self, args):
    return get_constants(self, args)
    
def action_transformer(self, args):
    """Adapted from the pddl.parser.domain.DomainTransformer.action_def method."""
    action_name = args[2]
    variables = args[6]

    # process action body
    _children = args[7].children
    action_body = {
        _children[i][1:]: _children[i + 1] for i in range(0, len(_children), 2)
    }
    a = Action(action_name, variables, **action_body, derive_condition=args[4])
    return a

def agent_transformer(self, args):
    """Transformer for a single agent."""
    if len(args) != 1:
        raise PDDLValidationError(f"Invalid agent definition: {args}")
    return args[0].value

def agents_transformer(self, args):
    """Transformer for agents."""
    # assign the agents
    self.agents = {a: Constant(a, "agent") for a in set(args[1:-1])}
    return {"agents": self.agents}

def atomic_formula_skeleton(self, args):   
    """Adapted from the pddl.parser.domain.DomainTransformer.atomic_formula_skeleton method."""
    pred_name = args[2] # get name of the predicate
    # have an "always known"
    ak = True if args[0] is not None else False
    # remove "always known" so variables are in the correct position
    args = args[1:]
    variables = self._formula_skeleton(args)
    p = Predicate(pred_name, *variables, always_known=ak)
    return p

def dc_derived_atomic_formula_term(self, args):
    """Need to confirm that there is a dlr__ variable somewhere in here."""
    variables = get_vars_only(args[-1])
    if not any("dlr__" in v.name for v in variables):
        raise PDDLValidationError(f"Derived atomic formula term {args[-1]} must contain a dlr__ variable.")
    return self.atomic_formula_term(args)

def terminal_predicate(self, args):
    domain_preds = self._predicates_by_name if hasattr(self, "_predicates_by_name") else self._domain_transformer._predicates_by_name
    pred_name = args[2].value
    terms = args[3:-1]
    if pred_name not in domain_preds:
        ak = False
        # raise PDDLValidationError(f"Predicate {pred_name} not defined in the domain!")
    else:
        for i in range(len(terms)):
            terms[i]._type_tags = domain_preds[pred_name].terms[i].type_tags
        ak = domain_preds[pred_name].always_known
    pred = Predicate(pred_name, *terms, always_known=ak)
    negated = True if args[1] is not None else False
    if negated and pred.always_known:
        raise PDDLValidationError("Cannot apply a '!' to a predicate that is always known.")
    return SeparatedRMLTerm([NOT_MODL()], pred) if negated else SeparatedRMLTerm(list(), pred)

def dollar_term_transformer(self, args):
    return Variable(f"dlr__{args[1].value}")

def return_token_val(self, args):
    return args.value

# ----- STRING AND PRINT FUNCTIONS -----

def new_action_str(self):
    """New action string adapted from the pddl.action.Action.__str__ method."""
    operator_str = "(:action {0}\n".format(self.name)
    if not self.post_processing_print:
        if self.derive_condition:
            operator_str += f"    :derive-condition {recursive_print(self.derive_condition)}\n"
    operator_str += f"    :parameters ({_typed_parameters(self.parameters)})\n"
    if self.precondition is not None:
        operator_str += f"    :precondition ({self.precondition.SYMBOL}{NL_AND_TABS}{NL_AND_TABS.join(map(str, self.precondition.operands))}{NL_AND_TAB})\n"
    if self.effect is not None:
        operator_str += f"    :effect ({self.effect.SYMBOL}{NL_AND_TABS}"
        for o in self.effect.operands:
            operator_str += f"{NL_AND_TABS}{o}"
            if o.comment:
                operator_str += f"; {o.comment}"
        operator_str += f"{NL_AND_TAB})" + "\n"
    operator_str += ")"
    return operator_str

def new_predicate_str_rmls_lifted(self):
    """New predicate string adapted from the pddl.logic.Predicate.__str__ method."""
    p_str = f"{self.name}"
    if self.arity == 0:
        p_str += f")"
    else:
        terms = f"{' '.join(map(str, self.terms))})" 
        p_str = f"{p_str} {terms}"
    if self.negated:
        p_str = f"(not_{p_str}"
    else:
        p_str = f"({p_str}"
    return p_str   

def new_predicate_str_rmls_str(self):
    """New predicate string adapted from the pddl.logic.Predicate.__str__ method."""
    p_str = f"{self.name}"
    if self.arity == 0:
        p_str += f")"
    else:
        terms = f"{'_'.join(map(str, self.terms))})" 
        p_str = f"{p_str}_{terms}"
    if self.negated:
        p_str = f"(not_{p_str}"
    else:
        p_str = f"({p_str}"
    return p_str   

def new_predicate_str_rmls_repr(self):
    """New predicate string adapted from the pddl.logic.Predicate.__str__ method."""
    p_str = f"{self.name}"
    if self.arity == 0:
        p_str += f")"
    else:
        terms = f"{' '.join(map(str, self.terms))})" 
        p_str = f"{p_str} {terms}"
    if self.negated:
        p_str = f"(!{p_str}"
    else:
        p_str = f"({p_str}"
    return p_str   

def new_not_str(self):
    return f"(not {str(self.argument)})"

def new_not_repr(self):
    return f"(not {repr(self.argument)})"

def new_and_repr(self):
    and_repr = "(and"
    for o in self.operands:
        and_repr += f" {repr(o)}"
    and_repr += ")"
    return and_repr

def new_when_repr(self):
    return f"(when {repr(self.condition)} {repr(self.effect)})"

def single_predicate_print_types(p: Predicate):
    """Taken from the pddl.formatter.print_predicates_with_types function, but modified to only print a single predicate."""
    if p.arity == 0:
        result = f"({p.name})"
    else:
        result = f"({p.name}"
        for t in p.terms:
            if len(t.type_tags) > 1:
                result += f" ?{t.name} - (either {' '.join(sorted(t.type_tags))})"
            else:
                result += (
                    f" ?{t.name} - {sorted(t.type_tags)[0]}"
                    if t.type_tags
                    else f" ?{t.name}"
                )
        result += ") "
    result += " "
    return result
    
def new_domain_str(self):
    """New domain string adapted from the pddl.core.Domain.__str__ method."""
    # adapted from the PDDL Domain class __str__ method
    result = f"(define (domain {self.name})"
    body = ""
    body += sort_and_print_collection("(:requirements ", self.requirements, ")\n")
    if not self.post_processing_print:
        body += f"(:agents {' '.join(sorted(self.agents.keys())) if self.agents.keys() else ''})\n"
    self._types = Types(self.types, self._requirements)
    types_str = print_types_or_functions_with_parents("(:types", self.types, ")\n")
    types_str = types_str.replace(" - object", "")  # remove the default object type
    body += types_str
    body += print_constants("(:constants", self.constants, ")\n")
    if self.predicates:
        pred_strs = NL_AND_TAB.join([str(p) for p in self.predicates])
        body += f"(:predicates{NL_AND_TAB}{pred_strs}\n)\n"
    if self.functions:
        body += print_types_or_functions_with_parents(
            "(:functions", self.functions, ")\n", print_function_skeleton
        )
    body += sort_and_print_collection(
        "",
        self.derived_predicates,
        "",
        to_string=lambda obj: str(obj) + "\n",
    )
    body += sort_and_print_collection(
        "",
        self.actions,
        "",
        to_string=lambda obj: str(obj) + "\n",
    )
    result = result + "\n" + indent(body, "\t") + "\n)"
    result = remove_empty_lines(result)

    return result

# ----- OTHER CLASS MODIFICATIONS -----
def new_action_init(self, *args, **kwargs):
    if "derive_condition" in kwargs:
        self._derive_condition = kwargs["derive_condition"]
        kwargs.pop("derive_condition")
    else:
        self._derive_condition = None
    self.orig_init(*args, **kwargs)

def derive_condition(self) -> SeparatedRMLTerm:
    return self._derive_condition

def check_name(name):
    if name in ["rml", "r", "ag"] or "dlr__" in name or "_anc_eff" in name:
        raise PDDLValidationError(f"Cannot use the name '{name}'; it is reserved for ancillary effects, lifted comprehension, or created lifted variables.")

def check_vars_names(variables: Sequence[Variable], names: Sequence[str]):
    """Check that the variable names and predicate names are not reserved."""
    for v in variables:
        check_name(v.name)
    for n in names:
        check_name(n)

def new_domain_init(self, *args, **kwargs):
    """New init function for the pddl.core.Domain that takes into account agents."""
    
    # now that we have the entire domain, we can check for illegal names.
    # first check the agent names
    for a in kwargs["agents"]:
        check_name(a)
    # then we check the predicates
    for p in kwargs["predicates"]:
        check_vars_names(*get_vars_names(p))
    # then we iterate through the actions
    for a in kwargs["actions"]:
        # check the action name and parameters
        check_name(a.name)
        if isinstance(a.derive_condition, SeparatedRMLTerm): 
            variables, names = get_vars_names(a.derive_condition)
            # dlr would have already been added, and is allowed here.
            variables = {v for v in variables if "dlr__" not in v.name} 
            check_vars_names(variables, names)
        for p in a.parameters:
            check_name(p.name)
        check_vars_names(*get_vars_names(a.precondition))
        check_vars_names(*get_vars_names(a.effect))
    self.agents = kwargs["agents"]
    kwargs["types"]["agent"] = None
    kwargs.pop("agents")
    self.orig_init(*args, **kwargs)

@TypeChecker.check_type.register
def _(self, rml: RML) -> None:
    """Check types annotations of an RML."""
    self.check_type(rml._get_root())

@TypeChecker.check_type.register
def _(self, sep: SeparatedRMLTerm) -> None:
    """Check types annotations of a separated RML term."""
    self.check_type(sep.term)

def new_predicate_eq(self, other):
    """New predicate equality check that takes into account the new always_known, modl, and negated terms."""
    # adapted from the PDDL Predicate class __eq__ method
    return (
            isinstance(other, Predicate)
            and self.name == other.name
            and self.arity == other.arity
            and self.terms == other.terms
            and self.always_known == other.always_known
            and self.negated == other.negated
        )

def new_predicate_hash(self):
    """New predicate hash that takes into account the new always_known and negated terms."""
    return hash((self.name, self.arity, self.terms, self.always_known, self.negated))

def new_predicate_init(self, *args, **kwargs):
    if "always_known" in kwargs:
        self._always_known = kwargs["always_known"]
        kwargs.pop("always_known")
    else:
        self._always_known = False
    if "negated" in kwargs:
        self._negated = kwargs["negated"]
        kwargs.pop("negated")
    else:
        self._negated = False
    self.orig_init(*args, **kwargs)

def negate_predicate(self):
    if self.always_known:
        warnings.warn(f"Applying a '!' to a Predicate {self} that is always known.", Warning)
        return cleaned_not(Predicate(self.name, *self.terms))
    return Predicate(self.name, *self.terms, always_known=self.always_known, negated=not self.negated)

def always_known(self) -> bool:
    return self._always_known

def negated(self) -> bool:
    return self._negated

def negate_not(self):
    return self.argument

# ----- GRAMMAR CONSTRUCTION -----

def inject_domain_grammar(label, rule, function, grammar_file=GRAMMAR_FILE):
    """Inject the new rule and its rule into the .lark file and assign the rule
    to a function in the transformer."""
    new_rule = f"\n{label}: {rule}\n"
    write_no_duplicate(new_rule, grammar_file)
    setattr(domain.DomainTransformer, label, function)

def modify_domain_classes(grounded):
    pddl.logic.base.Not._negate = negate_not
    pddl.logic.base.Not.__repr__ = new_not_repr
    pddl.logic.base.Not.__str__ = new_not_str
    pddl.logic.base.And.__repr__ = new_and_repr
    pddl.logic.effects.When.__repr__ = new_when_repr
    pddl.logic.predicates.Predicate.orig_init = pddl.logic.predicates.Predicate.__init__
    pddl.logic.predicates.Predicate.__init__ = new_predicate_init
    if grounded:
        pddl.logic.predicates.Predicate.__str__ = new_predicate_str_rmls_lifted
        pddl.logic.predicates.Predicate.__str__ = new_predicate_str_rmls_str
    pddl.logic.predicates.Predicate.__repr__ = new_predicate_str_rmls_repr
    pddl.logic.predicates.Predicate.__eq__ = new_predicate_eq
    pddl.logic.predicates.Predicate.__hash__ = new_predicate_hash
    setattr(Predicate, "always_known", property(always_known))
    setattr(Predicate, "negated", property(negated))
    pddl.logic.predicates.Predicate._negate = negate_predicate
    pddl.logic.predicates.Predicate._get_root = lambda self: self
    pddl.action.Action.orig_init = pddl.action.Action.__init__
    pddl.action.Action.__init__ = new_action_init
    pddl.action.Action.__str__ = new_action_str
    setattr(Action, "derive_condition", property(derive_condition))
    pddl.core.Domain.orig_init = pddl.core.Domain.__init__
    pddl.core.Domain.__init__ = new_domain_init
    pddl.core.Domain.__str__ = new_domain_str
    pddl.core.Domain.post_processing_print = False
    pddl.core.Action.post_processing_print = False

def modify_domain_classes_and_transformer(grounded):
    modify_domain_classes(grounded)
    # delete the start attribute (a new start rule will be made)
    delattr(domain.DomainTransformer, "start")
    delattr(domain.DomainTransformer, "constant")

# to build the domain grammar via Python magic
def construct_domain_grammar(grounded):
    """Construct the entire domain grammar."""
    modify_domain_classes_and_transformer(grounded)
    
    inject_domain_grammar("agents", "LPAR \":agents\" agent+ RPAR", agents_transformer)
    inject_domain_grammar("agent", "/[a-zA-Z_][a-zA-Z0-9_]*/", agent_transformer)
    replace_in_grammar(
        "LPAR DEFINE domain_def [requirements] [types] [constants] [predicates] [functions] structure_def* RPAR",
        "LPAR DEFINE domain_def agents [requirements] [types] [constants] [predicates] [functions] structure_def* RPAR"
    )   
    inject_domain_grammar("AK", "\"{AK}\"", basic_token_transformer)
    replace_in_grammar(
        "atomic_formula_skeleton:   LPAR NAME typed_list_variable RPAR",
        ""
    )
    inject_domain_grammar("atomic_formula_skeleton", "[AK] LPAR NAME typed_list_variable RPAR", atomic_formula_skeleton)
    inject_domain_grammar("dollar_term", "DLR AGENT DLR", dollar_term_transformer)
    inject_domain_grammar("DLR", "\"$\"", basic_token_transformer)
    inject_domain_grammar("derived_term", "const_or_var_term | dollar_term", return_option)
    inject_domain_grammar("ALWAYS", "\"always\"", return_token_val)
    inject_domain_grammar("NEVER", "\"never\"", return_token_val)
    inject_domain_grammar("derived_modl", "[EXC] LSQB modl_term COMMA derived_term RSQB | [EXC] LESSER_OP modl_term COMMA derived_term GREATER_OP", modl)
    inject_domain_grammar("basic_modl", "[EXC] LSQB modl_term COMMA const_or_var_term RSQB | [EXC] LESSER_OP modl_term COMMA const_or_var_term GREATER_OP", modl)

    inject_domain_grammar("derived_terminal_predicate", "LPAR [EXC] predicate derived_term* RPAR", terminal_predicate)
    inject_domain_grammar("derived_atomic_formula_term", "derived_modl* derived_terminal_predicate", atomic_formula_term)
    inject_domain_grammar("dc_derived_atomic_formula_term", "derived_atomic_formula_term", dc_derived_atomic_formula_term)
    inject_domain_grammar("derived_conditions", "ALWAYS | NEVER | dc_derived_atomic_formula_term", return_option)
    inject_domain_grammar("DERIVE_CONDITION", "\":derive-condition\"", basic_tokens_transformer)
    replace_in_grammar(
        "action_def:        LPAR ACTION NAME PARAMETERS action_parameters action_body_def RPAR",
        ""
    )
    inject_domain_grammar("action_def", "LPAR ACTION NAME DERIVE_CONDITION derived_conditions PARAMETERS action_parameters action_body_def RPAR", action_transformer)
    replace_in_grammar(
        "atomic_formula_term:   LPAR predicate term* RPAR",
        ""
    )
    inject_domain_grammar("terminal_predicate", "LPAR [EXC] predicate const_or_var_term* RPAR", terminal_predicate)
    inject_domain_grammar("atomic_formula_term", "basic_modl* terminal_predicate", atomic_formula_term)
    inject_domain_grammar("const_or_var_term", "constant | var", return_option)
    inject_domain_grammar("constant", "NAME", constant)
