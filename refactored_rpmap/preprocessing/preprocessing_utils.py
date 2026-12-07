from collections.abc import Sequence
from pddl.logic.base import And, Not, ForallCondition
from pddl.logic.effects import Forall, When
from ...parsing.core.anc_eff import *
from ...parsing.utils import cleaned_not, create_and

def check_intention_error(srt: SeparatedRMLTerm, action_names: Sequence[str]):
    if srt.nestings:
        n = srt.nestings[-1]
        if isinstance(n, Nesting) and (isinstance(n.mod_type, ActionMODLType) or isinstance(n.mod_type, PossibleActionMODLType)):
            if srt.term.name in action_names:
                return
            raise PDDLValidationError(f"Cannot intend a predicate {srt.term}; you can only intend an action.")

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

def gather_all_itn_preds(operators, problem, anc_effs):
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
    return itn_preds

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