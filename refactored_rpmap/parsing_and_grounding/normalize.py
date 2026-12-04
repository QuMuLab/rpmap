from collections.abc import Sequence

import pddl.core as pddl_core
from pddl.action import Action
from pddl.exceptions import PDDLValidationError
from pddl.logic.base import And, Not, ForallCondition
from pddl.logic.effects import Forall, When
from pddl.logic.predicates import Predicate
from pddl.logic.terms import Variable, Term
from .core.anc_eff import *
from .ground import check_intention_error
from .utils import cleaned_not, create_and


def gather_itn_preds(formula):
    itn_preds = set()
    for fo in formula:
        if isinstance(fo, Predicate):
            pass
        elif isinstance(fo, SeparatedRMLTerm):
            if not isinstance(fo.term, RMLOrPredTerm):

                if fo.nestings:
                    for n in fo.nestings:
                        if isinstance(n, NOT_MODL):
                            continue
                        elif isinstance(n, Nesting):
                            mod_type = n.mod_type
                        elif isinstance(n, MODLTermWNesting):
                            mod_type = n.modl.mod_type
                        else:
                            raise PDDLValidationError(f"Unknown nesting type {type(n)}.")
                        if isinstance(mod_type, ActionMODLType) or isinstance(mod_type, PossibleActionMODLType):
                            itn_preds.add(fo.term)
        elif isinstance(fo, ForallCondition):
            itn_preds.update(gather_itn_preds([fo.condition]))
        elif isinstance(fo, Forall):
            itn_preds.update(gather_itn_preds([fo.effect]))
        elif isinstance(fo, And):
            for o in fo.operands:
                itn_preds.update(gather_itn_preds([o]))
        elif isinstance(fo, Not):
            itn_preds.update(gather_itn_preds([fo.argument]))
        elif isinstance(fo, When):
            itn_preds.update(gather_itn_preds([fo.condition]))
            itn_preds.update(gather_itn_preds([fo.effect]))
        elif isinstance(fo, ListCompVar) or isinstance(fo, ListCompAgents) or isinstance(fo, ListCompVarAgents):
            itn_preds.update(gather_itn_preds([fo.term]))
        elif isinstance(fo, SeparatedRMLTerm):
            continue
        else:
            raise NotImplementedError("Unknown formula type: " + str(type(fo)))
    return itn_preds

def get_action_pred(action_name: str, action_param_dict):
    return Predicate(action_name, *action_param_dict[action_name])

def create_itn_action_preds(operators, problem, anc_effs, action_param_dict):
    operators = list(operators)
    itn_preds = set()
    # find all intention predicates
    itn_preds.update(gather_itn_preds(problem.init))
    itn_preds.update(gather_itn_preds(problem.goal))
    for a in operators:
        if isinstance(a.derive_condition, SeparatedRMLTerm):
            itn_preds.update(gather_itn_preds([a.derive_condition]))
        itn_preds.update(gather_itn_preds(a.precondition.operands))
        itn_preds.update(gather_itn_preds(a.effect.operands))
    for ae in anc_effs:
        for fo in ([ae.antecedent.rml] + ae.consequent.rml):
            itn_preds.update(gather_itn_preds([fo]))
    itn_preds_strs = {p.name for p in itn_preds}
    action_intention_f = set()
    for i in range(len(operators)):
        if operators[i].name in itn_preds_strs:
            action_pred = get_action_pred(operators[i].name, action_param_dict)
            action_iaps = [SeparatedRMLTerm([NOT_MODL(), Nesting(PossibleActionMODLType.PITN, Agent(Variable("itn_agent", ["agent"])))], action_pred)]
            operators[i] = Action(operators[i].name, operators[i].parameters, operators[i].precondition, create_and(list(operators[i].effect.operands) + action_iaps), derive_condition=operators[i].derive_condition)
            action_intention_f.add(action_pred)
    return set(operators), action_intention_f

def check_format(formula: Sequence, action_names: Sequence[str]):
    formulas = []
    for fo in formula:
        if isinstance(fo, NOT_MODL) or isinstance(fo, Term):
            formulas.append(fo)
        elif isinstance(fo, Predicate):
            # no predicate should be negated yet, since everything is separated
            if fo.negated:
                raise ValueError("Parsing error. Predicates should not be negated yet, as modalities (including negations) have not yet been applied.")
            formulas.append(fo)
        elif isinstance(fo, ForallCondition):
            formulas.extend(check_format(fo.condition.operands if isinstance(fo.condition, And) else [fo.condition], action_names))
        elif isinstance(fo, Forall):
            formulas.extend(check_format(fo.effect.operands if isinstance(fo.effect, And) else [fo.effect], action_names))
        elif isinstance(fo, And):
            formulas.append(create_and(check_format(fo.operands, action_names)))
        elif isinstance(fo, Not):
            if not isinstance(fo.argument, Predicate) and not isinstance(fo.argument, SeparatedRMLTerm):
                raise PDDLValidationError(f"'Not' was applied to {type(fo.argument)}. 'Not' can only be applied to an SRT or Predicate.")
            formulas.append(cleaned_not(list(check_format([fo.argument], action_names))[0]))
        elif isinstance(fo, When):
            # for formatting/consistency reasons, we want to force this into being an "And"
            condition = create_and(check_format(fo.condition.operands, action_names) if isinstance(fo.condition, And) else check_format([fo.condition], action_names))
            for e in fo.effect.operands if isinstance(fo.effect, And) else [fo.effect]:
                formulas.append(When(condition, create_and(check_format([e], action_names))))
        elif isinstance(fo, SeparatedRMLTerm):
            fo = SeparatedRMLTerm(list(check_format(fo.nestings, action_names)), list(check_format([fo.term], action_names))[0])
            check_intention_error(fo, action_names)
            formulas.append(fo)
        elif isinstance(fo, Nesting):
            if fo.child:
                raise ValueError("Nestings should not yet be nested (stored in a list, not nested with children).")
            formulas.append(Nesting(fo.mod_type, Agent(list(check_format([fo.agent.term], action_names))[0])))
        else:
            raise NotImplementedError("Unknown formula type: " + str(type(fo)))
    return formulas

def fix_itn_preds(fo: Variable | ListCompAgents | ListCompVar | ListCompVarAgents | SeparatedRMLTerm | Not | Predicate | RMLOrPredTerm, action_param_dict):
    # fix the object types if the predicate is an action predicate (since those are not defined in the domain, they end up getting created without object types).
    if isinstance(fo, Variable) or isinstance(fo, RMLOrPredTerm):
        return fo
    elif isinstance(fo, Sequence):
        return [fix_itn_preds(f, action_param_dict) for f in fo]
    elif isinstance(fo, Predicate):
        if fo.name in action_param_dict:
            terms = []
            for i in range(len(fo.terms)):
                terms.append(Variable(fo.terms[i].name, action_param_dict[fo.name][i].type_tags))
            return Predicate(fo.name, *terms)
        else:
            return fo
    elif isinstance(fo, SeparatedRMLTerm):
        return SeparatedRMLTerm(fo.nestings, fix_itn_preds(fo.term, action_param_dict))
    elif isinstance(fo, And):
        return create_and(fix_itn_preds(fo.operands, action_param_dict))
    elif isinstance(fo, ListCompAgents):
        return ListCompAgents(fix_itn_preds(fo.term, action_param_dict))
    elif isinstance(fo, ListCompVar):
        return ListCompVar(fix_itn_preds(fo.term, action_param_dict), fo.var)
    elif isinstance(fo, ListCompVarAgents):
        return ListCompVarAgents(fix_itn_preds(fo.term, action_param_dict), fo.var)
    elif isinstance(fo, Not):
        return cleaned_not(fix_itn_preds(fo.argument, action_param_dict))
    elif isinstance(fo, When):
        return When(fix_itn_preds(fo.condition, action_param_dict), fix_itn_preds(fo.effect, action_param_dict))
    elif isinstance(fo, ForallCondition):
        return ForallCondition(fix_itn_preds(fo.condition, action_param_dict), fo.variables)
    elif isinstance(fo, Forall):
        return Forall(fix_itn_preds(fo.effect, action_param_dict), fo.variables)
    else:
        raise NotImplementedError("Unknown formula type: " + str(type(fo)))

def fix_itn_preds_anc_effs(anc_effs, action_param_dict):
    fixed_anc_effs = []
    for anc_eff in anc_effs:
        antecedent = fix_itn_preds(anc_eff.antecedent.rml, action_param_dict) if isinstance(anc_eff.antecedent.rml, SeparatedRMLTerm) else anc_eff.rml
        cons_poscond = []
        cons_negcond = []
        cons_rml = []
        if anc_eff.consequent.poscond:
            for r in anc_eff.consequent.poscond:
                cons_poscond.append(fix_itn_preds(r, action_param_dict))
        if anc_eff.consequent.negcond:
            for r in anc_eff.consequent.negcond:
                cons_negcond.append(fix_itn_preds(r, action_param_dict))
        for r in anc_eff.consequent.rml:
            cons_rml.append(fix_itn_preds(r, action_param_dict))
        fixed_anc_effs.append(
            AncEff(
                anc_eff.name,
                anc_eff.parameters,
                Antecedent(anc_eff.antecedent.awareness, antecedent, anc_eff.antecedent.anceff_type),
                Consequent(cons_poscond, cons_negcond, cons_rml, anc_eff.consequent.anceff_type)
            )
        )
    return fixed_anc_effs

def fix_itn_preds_domain(actions, action_param_dict):
    fixed_actions = []
    for a in actions:
        precondition = fix_itn_preds(a.precondition, action_param_dict)
        effect = fix_itn_preds(a.effect, action_param_dict)
        derive_condition = fix_itn_preds(a.derive_condition, action_param_dict) if a.derive_condition and isinstance(a.derive_condition, SeparatedRMLTerm) else a.derive_condition
        fixed_actions.append(Action(a.name, a.parameters, precondition, effect, derive_condition=derive_condition))
    return fixed_actions

def check_action_format(action: Action, action_names: Sequence[str]):
    precondition = create_and(check_format(action.precondition.operands, action_names))
    effect = create_and(check_format(action.effect.operands, action_names))
    derive_condition = check_format([action.derive_condition], action_names)[0] if action.derive_condition and isinstance(action.derive_condition, SeparatedRMLTerm) else action.derive_condition
    return Action(action.name, action.parameters, precondition, effect, derive_condition=derive_condition)

def normalize_action_form(action):
    precondition = action.precondition if isinstance(action.precondition, And) else create_and([action.precondition])
    effect = action.effect if isinstance(action.effect, And) else create_and([action.effect])
    return Action(action.name, action.parameters, precondition, effect, derive_condition=action.derive_condition)

def apply_and_check_intention(anc_effs, domain, problem):
    # ensure the preconditions and actions are all in "And" form
    action_param_dict = {a.name: a.parameters for a in domain.actions}
    domain.action_param_dict = action_param_dict
    anc_effs = fix_itn_preds_anc_effs(anc_effs, domain.action_param_dict)
    actions, action_iaps = create_itn_action_preds([check_action_format(normalize_action_form(a), [o.name for o in domain.actions]) for a in domain.actions], problem, anc_effs, domain.action_param_dict)
    actions = fix_itn_preds_domain(actions, domain.action_param_dict)
    domain = pddl_core.Domain(
        name=domain.name,
        requirements=domain.requirements,
        types=domain.types,
        constants=domain.constants,
        predicates=domain.predicates | action_iaps,
        derived_predicates=domain.derived_predicates,
        functions=domain.functions,
        actions=actions,
        agents=domain.agents
    )
    domain.action_param_dict = action_param_dict
    return anc_effs, domain