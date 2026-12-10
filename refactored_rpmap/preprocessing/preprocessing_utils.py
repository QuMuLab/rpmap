from collections.abc import Sequence
from pddl.core import Domain, Problem
from pddl.logic.base import And, Not, ForallCondition
from pddl.logic.effects import Forall, When
from ..parsing.core.anc_eff import *
from ..utils import cleaned_not, create_and, create_valuations

def check_intention_error(srt: SeparatedRMLTerm, action_names: Sequence[str]):
    if srt.nestings:
        n = srt.nestings[-1]
        if isinstance(n, Nesting) and (isinstance(n.mod_type, ActionMODLType()) or isinstance(n.mod_type, PossibleActionMODLType())):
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
                        if isinstance(mod_type, ActionMODLType()) or isinstance(mod_type, PossibleActionMODLType()):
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

def ground_formula(formula: Sequence, assignment, domain):
    grounded_formulas = []
    for fo in formula:
        if isinstance(fo, Constant):
            grounded_formulas.append(fo)
        elif isinstance(fo, Variable):
            if "dlr__" not in fo.name:
                if fo.name not in assignment:
                    raise PDDLValidationError(f"Variable {fo.name} not defined; cannot ground.")
                grounded_formulas.append(assignment[fo.name])
            else:
                grounded_formulas.append(fo)
        elif isinstance(fo, Predicate):
            # no predicate should be negated yet, since everything is separated
            if fo.negated:
                raise ValueError("Parsing error. Predicates should not be negated yet, as modalities (including negations) have not yet been applied.")
            terms = ground_formula(fo.terms, assignment, domain)
            grounded_formulas.append(Predicate(fo.name, *terms, always_known=fo.always_known, negated=fo.negated))
        elif isinstance(fo, ForallCondition):
            variables = {v for v in fo.variables}
            val_generator = create_valuations(domain.gathered_constants, variables)
            for valuation in val_generator:
                var_names = [v.name for v in variables]
                for var_name, val in zip(var_names, valuation):
                    assignment[var_name] = val
                grounded_formulas.extend(ground_formula(fo.condition.operands if isinstance(fo.condition, And) else [fo.condition], assignment, domain))
            assignment = {}
        elif isinstance(fo, Forall):
            var_names = [v.name for v in fo.variables]
            val_generator = create_valuations(domain.gathered_constants, fo.variables)
            for valuation in val_generator:
                # need to add onto the existing assignment so we retain knowledge of outer variables
                for var_name, val in zip(var_names, valuation):
                    assignment[var_name] = val
                grounded_formulas.extend(ground_formula(fo.effect.operands if isinstance(fo.effect, And) else [fo.effect], assignment, domain))
            assignment = {}
        elif isinstance(fo, And):
            for o in fo.operands:
                grounded_formulas.extend(ground_formula([o], assignment, domain))
        elif isinstance(fo, Not):
            if not isinstance(fo.argument, Predicate) and not isinstance(fo.argument, SeparatedRMLTerm):
                raise PDDLValidationError(f"'Not' was applied to {type(fo.argument)}. 'Not' can only be applied to an SRT or Predicate.")
            grounded_formulas.append(cleaned_not(list(ground_formula(fo.argument.operands if isinstance(fo.argument, And) else [fo.argument], assignment, domain))[0]))
        elif isinstance(fo, When):
            cond = ground_formula([fo.condition], assignment, domain)
            # for formatting/consistency reasons, we want to force this into being an "And"
            eff = ground_formula([fo.effect], assignment, domain)
            for e in eff:
                grounded_formulas.append(When(create_and(cond), create_and([e])))
        elif isinstance(fo, SeparatedRMLTerm):
            fo = SeparatedRMLTerm(list(ground_formula(fo.nestings, assignment, domain)), list(ground_formula([fo.term], assignment, domain))[0])
            check_intention_error(fo, domain.action_param_dict.keys())
            grounded_formulas.append(fo)
        elif isinstance(fo, Nesting):
            if fo.child:
                raise ValueError("Nestings should not yet be nested (stored in a list, not nested with children).")
            grounded_formulas.append(Nesting(fo.mod_type, Agent(ground_formula([fo.agent.term], assignment, domain)[0])))
        elif isinstance(fo, NOT_MODL):
            grounded_formulas.append(fo)
        else:
            raise NotImplementedError("Unknown formula type: " + str(type(fo)))
    return grounded_formulas

# ----- NAME CHECKING -----
def check_name_in_domain(name: str, domain_pred_names: Sequence[str], domain_action_names: Sequence[str]):
    if name not in domain_pred_names | domain_action_names:
        raise PDDLValidationError(f"Name '{name}' not defined in the domain!")

def check_name_legal(name: str):
    if name in ["rml", "r", "ag"] or "dlr__" in name or "_anc_eff" in name:
        raise PDDLValidationError(f"Cannot use the name '{name}'; it is reserved for ancillary effects, lifted comprehension, or created lifted variables.")

def check_vars_names(variables: Sequence[Variable], names: Sequence[str], domain_pred_names: Sequence[str], domain_action_names: Sequence[str], parameters: Sequence[Variable] = None):
    """Check that the variable names and predicate names are not reserved.
    
    Note that the original pddl library doesn't check if variables are present in parameters, so we choose to ignore that for now.
    ("Forall" parameters would need to be considered). However, if in grounding mode, a PDDLValidationError will be thrown if there
    exists a variable outside of the parameters...
    """
    for v in variables:
        check_name_legal(v.name)
    for n in names:
        check_name_legal(n)
        check_name_in_domain(n, domain_pred_names, domain_action_names)

def check_domain(domain: Domain, predicate_names: Sequence[str], action_names: Sequence[str]):
    # now that we have the entire domain, we can check for illegal names.
    # first check the agent names
    for a in domain.agents:
        check_name_legal(a)
    # then we check the predicates
    for p in domain.predicates:
        check_vars_names(*get_vars_names(p), predicate_names, action_names)
    # then we iterate through the actions
    for a in domain.actions:
        # check the action name and parameters
        check_name_legal(a.name)
        for p in a.parameters:
            check_name_legal(p.name)
        if isinstance(a.derive_condition, SeparatedRMLTerm): 
            variables, names = get_vars_names(a.derive_condition)
            # dlr would have already been added, and is allowed here.
            variables = {v for v in variables if "dlr__" not in v.name} 
            check_vars_names(variables, names, predicate_names, action_names, a.parameters)
        check_vars_names(*get_vars_names(a.effect), predicate_names, action_names, a.parameters)
        check_vars_names(*get_vars_names(a.effect), predicate_names, action_names, a.parameters)

def check_problem(problem: Problem, predicate_names: Sequence[str], action_names: Sequence[str]):
    # check the problem name
    check_name_legal(problem.name)
    # check the init and goal formulas
    for f in problem.init:
        check_vars_names(*get_vars_names(f), predicate_names, action_names)
    for f in problem.goal:
        check_vars_names(*get_vars_names(f), predicate_names, action_names)

def check_anc_effs(anc_effs: Sequence[AncEff], predicate_names: Sequence[str], action_names: Sequence[str]):
    for anc_eff in anc_effs:
        check_name_legal(anc_eff.name)
        if anc_eff.parameters:
            for f in anc_eff.parameters:
                check_vars_names(*get_vars_names(f), predicate_names, action_names)
        awareness = anc_eff.antecedent.awareness
        all_terms = [anc_eff.antecedent.rml]
        check_vars_names(*get_vars_names(anc_eff.antecedent.rml), predicate_names, action_names)
        if anc_eff.consequent.poscond:
            all_terms.extend(anc_eff.consequent.poscond)
        if anc_eff.consequent.negcond:
            all_terms.extend(anc_eff.consequent.negcond)
        all_terms.extend(anc_eff.consequent.rml)
        for f in all_terms:
            f_vars, f_names = get_vars_names(f)
            if awareness:
                # dlr variables would be allowed if awareness is being utilized
                f_vars = [v for v in f_vars if "dlr__" not in v.name]
            check_vars_names(f_vars, f_names, predicate_names, action_names)