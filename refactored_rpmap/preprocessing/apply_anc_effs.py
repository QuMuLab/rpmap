from abc import ABC, abstractmethod
from typing import Sequence
import itertools
import time
from pddl.core import Domain, Problem
from pddl.logic.base import And
from pddl.logic.effects import When, Forall
from ..parsing.core.anc_eff import *
from ..parsing.parsing_utils import cleaned_not, create_and, create_valuations
from .preprocessing_utils import ground_formula

class ApplyAncEffs(ABC):
    @staticmethod
    def _gen_id(term):
        """Generate a unique ID for a condition based on its string representation."""
        # make it a unique 5-character hash
        import hashlib
        m = hashlib.md5()
        m.update(str(hash(term)).encode("utf-8"))
        return m.hexdigest()[:8]

    def _check_ant_rml_nestings(self, ant_rml: SeparatedRMLTerm, cond: SeparatedRMLTerm, soft_check: bool):
        if isinstance(ant_rml.nestings[0], MODLTermWNesting):
            self.nesting_terms = []
            if not cond.nestings:
                self.nesting_terms = None
                return False
            nesting_term = ant_rml.nestings[0]
            if isinstance(nesting_term, TrailingNesting):
                if cond.nestings[0].mod_type == nesting_term.modl.mod_type:
                    nesting_terms = cond.nestings[1:] if len(cond.nestings) > 1 else list()
                    self.nesting_terms.append([])
                    self.nesting_terms.append(nesting_terms)
                    self.nesting_terms = [self.nesting_terms]
                    self.var_assignment[nesting_term.modl.agent.term] = cond.nestings[0].agent.term
                    return True
                self.nesting_terms = None
                return False
            elif isinstance(nesting_term, LeadingNesting):
                if cond.nestings[-1].mod_type == nesting_term.modl.mod_type:
                    nesting_terms = cond.nestings[:-1] if len(cond.nestings) > 1 else list()
                    self.nesting_terms.append(nesting_terms)
                    self.nesting_terms.append([])
                    self.nesting_terms = [self.nesting_terms]
                    self.var_assignment[nesting_term.modl.agent.term] = cond.nestings[-1].agent.term
                    return True
                self.nesting_terms = None
                return False
            elif isinstance(nesting_term, LeadingTrailingNesting):
                found_idxs = [i for i in range(len(cond.nestings)) if cond.nestings[i].mod_type == nesting_term.modl.mod_type]
                if not found_idxs:
                    self.nesting_terms = None
                    return False
                self.var_assignment[nesting_term.modl.agent.term] = list()
                for i in found_idxs:
                    nesting_terms = [cond.nestings[:i]]
                    nesting_terms.append(cond.nestings[i + 1:]  if i < len(cond.nestings) - 1 else [])
                    self.nesting_terms.append(nesting_terms)
                    self.var_assignment[nesting_term.modl.agent.term].append(cond.nestings[i].agent.term)
                return True
            else:
                raise PDDLValidationError("Unknown {nesting} term type " + str(type(nesting_term)))
        else:
            # need to check if the antecedent nesting "begins" the cond nesting (for {rml})
            if soft_check:
                if len(ant_rml.nestings) > len(cond.nestings):
                    return False
            # need to check if the antecedent nesting matches the cond nesting exactly (for {pred})
            else:
                if len(ant_rml.nestings) != len(cond.nestings):
                    return False
            for i in range(len(ant_rml.nestings)):
                if ant_rml.nestings[i].mod_type != cond.nestings[i].mod_type:
                    return False
                if isinstance(ant_rml.nestings[i], Nesting):
                    self.var_assignment[ant_rml.nestings[i].agent.term] = cond.nestings[i].agent.term
            return True

    def _check_ant_match(self, ant_rml: SeparatedRMLTerm, ant_rml_type: str, next_term: Not | When | SeparatedRMLTerm, awareness: bool = False, derive_condition: str | SeparatedRMLTerm = "never"):
        # if dealing with a When statement, we need to compare against the When effect.
        if isinstance(next_term, When):
            # note that When formulas already been normalized such that every When has only one effect
            # there is a possibility it is a Not instead though
            next_term = next_term.effect.operands[0] if isinstance(next_term.effect, And) else next_term.effect
        # compare Not status with the antecedent type status
        if (ant_rml_type == "del" and not isinstance(next_term, Not)) or (isinstance(next_term, Not) and ant_rml_type != "del"):
            return False
        # if dealing with a Not statement, we need to compare against the argument.
        if isinstance(next_term, Not): 
            # Not has been checked in normalization such that it can take an RML, Predicate, or SeparatedRMLTerm
            next_term = next_term.argument
        if awareness:
            if derive_condition == "never":
                return False
        if isinstance(next_term, SeparatedRMLTerm):
            if isinstance(ant_rml.term, RMLTerm):
                if ant_rml.nestings:
                    if self._check_ant_rml_nestings(ant_rml, next_term, soft_check=True):
                        # if dealing with a {nesting} term type, then anything remaining will have already been stored in self.nesting_terms
                        # also note that the MODLTermWNesting case currently is only allowed to match with RMLTerms (at the parsing level)
                        if isinstance(ant_rml.nestings[0], MODLTermWNesting):
                            self.rml = SeparatedRMLTerm(list(), next_term.term)
                        else:
                            remaining_cond_nestings = next_term.nestings[len(ant_rml.nestings):] if len(next_term.nestings) > len(ant_rml.nestings) else []
                            self.rml = SeparatedRMLTerm(remaining_cond_nestings, next_term.term)
                        return True
                    return False
                # if there's no antecedent nestings, then anything can be matched.
                else:
                    self.rml = next_term
                    return True
            elif isinstance(ant_rml.term, RMLTermNegated):
                # indicates that the next term is a Predicate (no modalities) and also is not negated.
                if not next_term.nestings: 
                    return False
                if ant_rml.nestings:
                    if not self._check_ant_rml_nestings(ant_rml, next_term, soft_check=True):
                        return False
                # create a copy of the next_term's nestings after the RML point, and add a negation.
                # we basically want to isolate the {rml}.
                temp_nestings = [NOT_MODL()] + next_term.nestings[len(ant_rml.nestings):] if len(next_term.nestings) > len(ant_rml.nestings) else []
                # recreate the SeparatedRMLTerm with these new nestings, which will also put the nestings in normal form.
                self.rml = SeparatedRMLTerm(temp_nestings, next_term.term)
                return True
            elif isinstance(ant_rml.term, PredTerm) or isinstance(ant_rml.term, PredTermNegated):
                if isinstance(ant_rml.term, PredTermNegated):
                    # ensures that next_term has a negation
                    if not next_term.nestings or next_term.nestings[-1] != NOT_MODL(): 
                        return False
                    # remove the last negation from the next_term nestings, since that matches the '!' in '!{pred}'
                    next_term = SeparatedRMLTerm(next_term.nestings[:-1], next_term.term)
                if ant_rml.nestings:
                    if not self._check_ant_rml_nestings(ant_rml, next_term, soft_check=False):
                        return False
                else:
                    if next_term.nestings:
                        return False
                self.pred = next_term.term
                return True
            elif isinstance(ant_rml.term, Predicate):
                if ant_rml.nestings:
                    if not self._check_ant_rml_nestings(ant_rml, next_term, soft_check=False):
                        return False
                else:
                    if next_term.nestings:
                        return False
                if ant_rml.term.name == next_term.term.name and ant_rml.term.arity == next_term.term.arity:
                    for i in range(len(ant_rml.term.terms)):
                        self.var_assignment[ant_rml.term.terms[i]] = next_term.term.terms[i]
                    return True
                return False
            else:
                raise PDDLValidationError(f"Unknown Antecedent term type {type(ant_rml.term)}")
        else:
            raise PDDLValidationError(f"Unknown next_term type {type(next_term)}")

    def _get_positive_conds(self):
        return [c for c in self.raw_conds if not isinstance(c, Not)]

    def _get_negative_conds(self):
        return [cleaned_not(c) for c in self.raw_conds if isinstance(c, Not)]

    def _get_pos_or_neg_conds(self, var: Variable):
        if var == Variable("pos"):
            return self._get_positive_conds()
        elif var == Variable("neg"):
            return self._get_negative_conds()
        else:
            raise ValueError(f"Unknown variable {var}.")

    @abstractmethod
    def _get_var_assignment(self, var: Variable):
        pass

    def _ground_srt(self, new_rml: SeparatedRMLTerm):
        nestings = []
        for n in new_rml.nestings:
            if isinstance(n, Nesting):
                nestings.append(Nesting(n.mod_type, Agent(self._get_var_assignment(n.agent.term))) if isinstance(n.agent.term, Variable) else n)
            elif isinstance(n, MODLTermWNesting):
                nestings.append(n.__class__(Nesting(n.modl.mod_type, Agent(self._get_var_assignment(n.modl.agent.term)))) if isinstance(n.modl.agent.term, Variable) else n)
            elif isinstance(n, NOT_MODL):
                nestings.append(n)
            else:
                raise ValueError(f"Unknown nesting type {type(n)}.")
        if isinstance(new_rml.term, Predicate):
            terms = list(new_rml.term.terms)
            for i in range(len(terms)):
                if isinstance(terms[i], Variable):
                    terms[i] = self._get_var_assignment(terms[i])
            term = Predicate(new_rml.term.name, *tuple(terms), always_known=new_rml.term.always_known, negated=new_rml.term.negated)
        else:
            term = new_rml.term
        return SeparatedRMLTerm(nestings, term)

    @staticmethod
    def _rml_to_lifted_rml(rml: Predicate | RML | Not):
        if isinstance(rml, Predicate):
            return rml
        elif isinstance(rml, Not):
            return cleaned_not(ApplyAncEffs._rml_to_lifted_rml(rml.argument))
        else:
            modls = [(rml.mod_type.name, rml.agent.term)]
            current = rml
            while isinstance(current.child, RML):
                current = current.child
                if isinstance(current, RML):
                    modls.append((current.mod_type.name, current.agent.term))
            modl_names = [m[0] for m in modls]
            if current.child.negated:
                modl_names.append("not")
            return Predicate("_".join(modl_names) + "_" + current.child.name, *[m[1] for m in modls], *current.child.terms)

    @staticmethod
    def _terms_to_rml(terms: list[Nesting | NOT_MODL | Predicate]):
        for i in range(len(terms) - 2, - 1, - 1):
            terms[i] = cleaned_not(terms[i + 1]) if terms[i] == Not else terms[i](terms[i + 1])
        return terms[0]

    @staticmethod
    def _extend_srt_terms(srt: SeparatedRMLTerm | Not, existing_nestings: list[Nesting | NOT_MODL] = None):
        rml_terms = list() if not existing_nestings else existing_nestings
        if isinstance(srt, Not):
            srt = srt.argument
            rml_terms.append(Not)
        rml_terms.extend(srt.nestings)
        return (rml_terms, srt.term)

    @staticmethod
    def _srt_to_rml(srt: SeparatedRMLTerm | Not, existing_nestings: list[Nesting | NOT_MODL] = None):
        rml_terms, term = ApplyAncEffs._extend_srt_terms(srt, existing_nestings)
        rml_terms.append(term)
        return ApplyAncEffs._terms_to_rml(rml_terms)

    @staticmethod
    def _term_to_rml(term: And | When | SeparatedRMLTerm | Not | Predicate, existing_nestings: list[Nesting | NOT_MODL] = None, to_lifted=False):
        if isinstance(term, Predicate):
            return term
        elif isinstance(term, Not):
            return cleaned_not(ApplyAncEffs._term_to_rml(term.argument, existing_nestings, to_lifted))
        elif isinstance(term, SeparatedRMLTerm):
            rml = ApplyAncEffs._srt_to_rml(term, existing_nestings)
            return ApplyAncEffs._rml_to_lifted_rml(rml) if to_lifted else rml
        elif isinstance(term, And):
            return create_and([ApplyAncEffs._term_to_rml(o, existing_nestings, to_lifted) for o in term.operands])
        elif isinstance(term, When):
            return When(ApplyAncEffs._term_to_rml(term.condition, existing_nestings, to_lifted), ApplyAncEffs._term_to_rml(term.effect, existing_nestings, to_lifted))
        elif isinstance(term, Forall):
            return Forall(ApplyAncEffs._term_to_rml(term.effect, existing_nestings, to_lifted), term.variables)
        else:
            raise ValueError(f"Invalid term type: {type(term)}")

    def _apply_rml(self, new_rml: SeparatedRMLTerm):
        new_rml = self._ground_srt(new_rml)
        if self.nesting_terms:
            rml_terms = []
            if isinstance(new_rml.nestings[0], LeadingNesting):
                rml_terms.extend(self.nesting_terms[self.current_nesting_idx][0])
                rml_terms.append(new_rml.nestings[0].modl)
            elif isinstance(new_rml.nestings[0], TrailingNesting):
                rml_terms.append(new_rml.nestings[0].modl)
                rml_terms.extend(self.nesting_terms[self.current_nesting_idx][0])
            elif isinstance(new_rml.nestings[0], LeadingTrailingNesting):
                rml_terms.extend(self.nesting_terms[self.current_nesting_idx][0])
                rml_terms.append(new_rml.nestings[0].modl)
                rml_terms.extend(self.nesting_terms[self.current_nesting_idx][1])
            else:
                raise ValueError(f"Unknown nesting type {type(new_rml.nestings[0])}.")
        else:
            rml_terms = new_rml.nestings
        if isinstance(new_rml.term, PredTermNegated) or isinstance(new_rml.term, RMLTermNegated) or isinstance(new_rml.term, RTermNegated):
            rml_terms.append(NOT_MODL())
        if isinstance(new_rml.term, RMLTerm) or isinstance(new_rml.term, RMLTermNegated):
            srt = self.rml
        elif isinstance(new_rml.term, PredTerm) or isinstance(new_rml.term, PredTermNegated):
            srt = self.pred
        elif isinstance(new_rml.term, RTerm) or isinstance(new_rml.term, RTermNegated):
            srt = self.r
        elif isinstance(new_rml.term, Predicate):
            srt = SeparatedRMLTerm(list(), new_rml.term)
        else:
            raise ValueError(f"Unknown term type {type(new_rml.term)}.")
        rml_terms, term = ApplyAncEffs._extend_srt_terms(srt, rml_terms)
        return SeparatedRMLTerm(rml_terms, term)

    def _apply_rml_r(self, pos_or_neg_conds, rml_term):
        rmls = []
        for c in pos_or_neg_conds:
            self.r = c
            rmls.append(self._apply_rml(rml_term))
        return rmls

    @abstractmethod
    def _ground_list_comp_agents(self, cond_or_rml):
        pass

    @abstractmethod
    def _ground_list_comp_var_agents(self, cond_or_rml):
        pass

    def _ground_cond_or_rml(self, cond_or_rml):
        if cond_or_rml in [Variable("pos"), Variable("neg")]:
            return self._get_pos_or_neg_conds(cond_or_rml)
        elif isinstance(cond_or_rml, ListCompVar):
            pos_or_neg_conds = self._get_pos_or_neg_conds(cond_or_rml.var)
            for i in range(len(pos_or_neg_conds)):
                self.r = pos_or_neg_conds[i]
                pos_or_neg_conds[i] = self._apply_rml(cond_or_rml.term)
            return pos_or_neg_conds
        elif isinstance(cond_or_rml, ListCompAgents):
            return self._ground_list_comp_agents(cond_or_rml)
        elif isinstance(cond_or_rml, ListCompVarAgents):
            return self._ground_list_comp_var_agents(cond_or_rml)
        elif isinstance(cond_or_rml, SeparatedRMLTerm):
            return [self._apply_rml(cond_or_rml)]
        elif isinstance(cond_or_rml, Not):
            return [cleaned_not(self._ground_cond_or_rml(cond_or_rml.argument)[0])]
        else:
            raise ValueError(f"Unknown condition type {type(cond_or_rml)}")

    def _get_raw_conds(self, next_term):
        return list(next_term.condition.operands) if isinstance(next_term, When) else []

    def _get_conds(self, poscond, negcond, next_term):
        self.raw_conds = self._get_raw_conds(next_term)
        conds = []
        if poscond:
            for c in poscond:
                conds.extend(self._ground_cond_or_rml(c))
        if negcond:
            for c in negcond:
                conds.extend([cleaned_not(gc) for gc in self._ground_cond_or_rml(c)])
        return conds

    @staticmethod
    def _simplify_always_known(operand_term: SeparatedRMLTerm | Not):
        operand_term = operand_term
        if isinstance(operand_term, SeparatedRMLTerm):
            return SeparatedRMLTerm([n for n in operand_term.nestings if isinstance(n, NOT_MODL)], operand_term.term) if operand_term.term.always_known and operand_term.nestings else operand_term
        elif isinstance(operand_term, Not):
            return cleaned_not(ApplyAncEffs._simplify_always_known(operand_term.argument))
        else:
            raise ValueError(f"Unknown term type {type(operand_term)}")

    def _simplify_and_check_depth(self, term: When | And | Not | SeparatedRMLTerm):
        if isinstance(term, Predicate) or isinstance(term, Not):
            return term
        elif isinstance(term, SeparatedRMLTerm):
            self.max_depth_detected = max(self.max_depth_detected, len([t for t in term.nestings if not isinstance(t, NOT_MODL)]))
            return term
        elif isinstance(term, And):
            for i in range(len(term.operands)):
                term._operands[i] = ApplyAncEffs._simplify_always_known(term.operands[i])
            return list({ApplyAncEffs._sorted_str(ApplyAncEffs._term_to_rml(t)): self._simplify_and_check_depth(t) for t in term.operands}.values())
        elif isinstance(term, When):
            when = When(create_and(self._simplify_and_check_depth(term.condition)), create_and(self._simplify_and_check_depth(term.effect)))
            if len(when.effect.operands) > 1:
                return [When(when.condition, create_and([e])) for e in when.effect.operands]
            return [when]
        else:
            raise ValueError(f"Unknown type {type(term)}.")

    def _apply_anc_eff(self, anc_eff_cons: Consequent, next_term, awareness: bool, derive_condition: str | SeparatedRMLTerm):
        conds = self._get_conds(anc_eff_cons.poscond, anc_eff_cons.negcond, next_term)
        # the derive condition is specified in the domain as part of the action and is already grounded
        if awareness and isinstance(derive_condition, SeparatedRMLTerm):
            if self.lifted:
                # with the exception of any "dlr" variables, the variables in the derived condition matches the action parameters by default.
                for var in ApplyAncEffs._get_vars(derive_condition):
                    if "dlr__" in var.name:
                        continue
                    self.var_assignment[var] = var
            conds.extend(self._ground_cond_or_rml(derive_condition))
        eff = []
        for term in anc_eff_cons.rml: 
            for g_term in self._ground_cond_or_rml(term):
                eff.append(g_term if anc_eff_cons.anceff_type == "add" else cleaned_not(g_term))
        return self._simplify_and_check_depth(When(create_and(conds), create_and(eff))) if conds else self._simplify_and_check_depth(create_and(eff))

    def _apply_anc_eff_all_nestings(self, anc_eff_cons: Consequent, next_term, awareness: bool, derive_condition: str | SeparatedRMLTerm):
        if self.nesting_terms:
            results = []
            for i in range(len(self.nesting_terms)):
                self.current_nesting_idx = i
                results.extend(self._apply_anc_eff(anc_eff_cons, next_term, awareness, derive_condition))
            return results
        else:
            return self._apply_anc_eff(anc_eff_cons, next_term, awareness, derive_condition)

    @staticmethod
    def _sort_operands(term: And):
        return create_and(sorted(term.operands, key=lambda x: repr(x)))

    @staticmethod
    def _sorted_str(term: Predicate | RML | SeparatedRMLTerm | Not | And | When):
        """Return the operands sorted by their string representation."""
        # note that Not can only be applied to an RML/Predicate/SeparatedRMLTerm
        if isinstance(term, Predicate) or isinstance(term, RML) or isinstance(term, SeparatedRMLTerm) or isinstance(term, Not):
            return repr(term)
        elif isinstance(term, And):
            return repr(ApplyAncEffs._sort_operands(term))
        elif isinstance(term, When):
            return repr(When(ApplyAncEffs._sort_operands(term.condition), ApplyAncEffs._sort_operands(term.effect)))
        else:
            raise ValueError(f"Invalid term type: {type(term)}")

    @staticmethod
    def _check_a_subsumed_by_b(a_cond: And, b_cond: And):
        """e.g. a = (when (and (a) (b)) (and(r))), b = (when (and (a)) (and (r))), a is subsumed by b"""
        return all([f in a_cond.operands for f in b_cond.operands])

    @staticmethod
    def _simplify_against_precondition(next_term, precondition):
        cond = []
        for c in next_term.condition.operands:
            # remove any conditions already in the precondition
            if c not in precondition.operands:
                cond.append(c)
            # forget this next term if it includes any condition that contradict with the precondition
            if cleaned_not(c) in precondition.operands:
                return None
        simplify = When(create_and(cond), next_term.effect) if cond else next_term.effect
        simplify.id = ApplyAncEffs._gen_id(simplify)
        simplify.comment = next_term.comment
        return simplify

    @abstractmethod
    def _generate_all_rmls(self):
        pass

    @abstractmethod
    def apply_anc_effs(self):
        pass

    def _simplify_w_pre_check_sub(self, condleft, processed_conds, action):
        next_term = condleft.pop(0)
        next_term_rep = ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(next_term))
        if next_term_rep not in processed_conds:
            if isinstance(next_term, When):
                next_term = ApplyAncEffs.simplify_against_precondition(next_term, action.precondition if action else And())
                if not next_term:
                    return False
            if isinstance(next_term, And):
                # split this up to add to the conds to process and continue
                for o in next_term.operands:
                    o.id = ApplyAncEffs.gen_id(o)
                condleft.extend(next_term.operands)
                return False
            if isinstance(next_term, When):
                already_subsumed = False
                to_del = []
                for term in processed_conds.values():
                    if isinstance(term, When):
                        if next_term.effect == term.effect:
                            # if it's subsumed by anything already processed, skip it
                            if ApplyAncEffs.check_a_subsumed_by_b(next_term.condition, term.condition):
                                already_subsumed = True
                                break
                            # if it subsumes anything already processed, toss that
                            if ApplyAncEffs.check_a_subsumed_by_b(term.condition, next_term.condition):
                                to_del.append(term)
                if already_subsumed:
                    return False
                for td in to_del:
                    del processed_conds[ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(td))]
            processed_conds[next_term_rep] = next_term
            return True
        return False

    @abstractmethod
    def _apply_anc_effs_to_action(self, next_term, action, anc_effs = None):
        pass

class ApplyAncEffsLifted(ApplyAncEffs):
    def __init__(self, anc_effs: list[AncEff], domain: Domain, problem: Problem, effs_to_apply: list[str] = None, agent_ref_cap: int = 10):
        anc_effs = {a.name: a for a in anc_effs}
        self.anc_effs = (
            {a: anc_effs[a] for a in anc_effs if a in effs_to_apply}
            if effs_to_apply
            else anc_effs
        )
        self.agent_ref_cap = agent_ref_cap
        self.current_lifted_vars = set()
        self.domain: Domain = domain
        self.problem: Problem = problem
        self.agents: Sequence[Agent] = domain.agents
        self.rml: SeparatedRMLTerm = None
        self.pred: Predicate = None
        self.nesting_terms: list[list[list[Nesting]]] = None
        self.current_nesting_idx = 0
        self.raw_conds: list[Not | SeparatedRMLTerm | Predicate] = None
        self.var_assignment: dict[Variable, Term] = {}
        self.max_depth_detected = 0

    def _reset(self):
        self.rml = None
        self.pred = None
        self.nesting_terms = None
        self.current_nesting_idx = 0
        self.var_assignment = {}
        self.raw_conds = None
        self.max_depth_detected = 0
        self.current_lifted_vars = {Variable(v.name, v.type_tags) for v in self.current_action_vars}

    def _get_var_assignment(self, var: Variable):
        if var in self.var_assignment:
            return self.var_assignment[var]
        else:
            # if a variable is not in self.var_assignment, then the ancillary effect introduced a new variable.
            # this is OK, it just means there are variables not strictly used for unification.
            # now we need to come up with a new variable name, so that the meaning isn't accidentally overloaded with an existing action parameter...
            # these variables will be used to construct a Forall downstream.
            var_name = "_".join(list(var.type_tags) + ["anc_eff_var"])
            relevant_vars = [v for v in self.current_vars if var_name in v.name]
            max_idx = 0
            for v in relevant_vars:
                if "__" in v.name and v.name.split("__")[1].isdigit():
                    max_idx = max(int(v.name.split("__")[1]), max_idx)
            self.var_assignment[var] = Variable(f"{var_name}__{max_idx + 1}", var.type_tags)
            return self.var_assignment[var]

    def _ground_list_comp_agents(self, cond_or_rml):
        self.var_assignment[Variable("ag", ["agent"])] = Variable("ag", ["agent"])
        return [self._apply_rml(cond_or_rml.term)]

    def _ground_list_comp_var_agents(self, cond_or_rml):
        self.var_assignment[Variable("ag", ["agent"])] = Variable("ag", ["agent"])
        return [self._apply_rml(cond_or_rml.term)]

    @staticmethod
    def _check_term_overlap(new_term, existing_terms):
        if new_term.name in [t.name for t in existing_terms]:
            raise ValueError(f"Term name {new_term.name} conflicts with existing term names.")

    def _generate_all_rmls(self):
        ITN_AGENT_VAR = Variable(f"itn_ag", ["agent"])
        preds_only = [p for p in self.domain.predicates if isinstance(p, Predicate)]
        variants = set()
        variants.update(SeparatedRMLTerm(list(), p) for p in preds_only)
        variants.update(SeparatedRMLTerm([NOT_MODL()], p) for p in preds_only if not p.always_known)
        action_names = set(a.name for a in self.domain.actions)
        for p in preds_only:
            if p.name in action_names:
                for action_modl in {*ActionMODLType, *PossibleActionMODLType}:
                    for negation_status in (True, False):
                            ApplyAncEffs._check_term_overlap(ITN_AGENT_VAR, p.terms)
                            variant_nestings = [NOT_MODL()] if negation_status else list()
                            variant_nestings.append(Nesting(action_modl, Agent(ITN_AGENT_VAR)))
                            srt = SeparatedRMLTerm(variant_nestings, p)
                            variants.add(srt)
        for depth in range(1, self.problem.depth + 1):
            for p in preds_only:
                if not p.always_known:
                    # all negation possibilities
                    for negation_status in (True, False):
                        # generate all possible combinations of generic MODL types for the given depth
                        for generic_modl_permutation in list(itertools.product({*GenericMODLType, *PossibleGenericMODLType}, repeat=depth)):
                            # generate some agent variable names separate from any term names currently being used
                            agent_vars = [Variable(f"agent_{i}", ["agent"]) for i in range(depth)]
                            for agent_var in agent_vars:
                                ApplyAncEffs._check_term_overlap(agent_var, p.terms)
                            variant_nestings = [NOT_MODL()] if negation_status else list() 
                            variant_nestings.extend([Nesting(generic_modl_permutation[i], Agent(agent_vars[i])) for i in range(depth)])
                            srt_variant = SeparatedRMLTerm(variant_nestings, p)
                            if p.name not in action_names:
                                variants.add(srt_variant)
                            # add action modality variants if the predicate name matches an action name and the last nesting is not an action modality
                            if depth + 1 <= self.problem.depth and p.name in action_names and not isinstance(variant_nestings[-1], ActionMODLType) and not isinstance(variant_nestings[-1], PossibleActionMODLType):
                                for action_modl in {*ActionMODLType, *PossibleActionMODLType}:
                                        am_variant_nestings = [v for v in variant_nestings]
                                        ApplyAncEffs._check_term_overlap(ITN_AGENT_VAR, p.terms)
                                        am_variant_nestings.append(Nesting(action_modl, Agent(ITN_AGENT_VAR)))
                                        srt_variant = SeparatedRMLTerm(am_variant_nestings, p)
                                        variants.add(srt_variant)
        return variants

    def _create_grounded_rmls(self, all_rmls):
        formulas = {}
        for r in all_rmls:
            variables = ApplyAncEffs.get_vars(r)
            val_generator = create_valuations(self.domain.gathered_constants, variables)
            var_names = [v.name for v in variables]
            for valuation in val_generator:
                assignment = {var_name: val for var_name, val in zip(var_names, valuation)}
                for gr in ground_formula([r], assignment, self.domain):
                    formulas[ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(gr))] = gr
        return formulas

    @staticmethod
    def _get_vars(term: SeparatedRMLTerm | Not | And | When):
        vars = set()
        if isinstance(term, Not):
            return ApplyAncEffs._get_vars(term.argument)
        elif isinstance(term, And):
            for o in term.operands:
                vars.update(ApplyAncEffs._get_vars(o))
            return vars
        elif isinstance(term, SeparatedRMLTerm):
            for n in term.nestings:
                if isinstance(n, Nesting) and isinstance(n.agent.term, Variable):
                    vars.add(n.agent.term)
                elif isinstance(n, MODLTermWNesting):
                    vars.add(ApplyAncEffs._get_vars(n.modl.agent.term))
            if isinstance(term.term, Predicate):
                for t in term.term.terms:
                    if isinstance(t, Variable):
                        vars.add(t)
            return vars
        elif isinstance(term, When):
            return ApplyAncEffs._get_vars(term.condition) | ApplyAncEffs._get_vars(term.effect)
        else:
            raise ValueError(f"Unknown term type {type(term)}.")

    def apply_anc_effs_to_action(self, next_term, action, anc_effs = None):
        anc_effs = {a: self.anc_effs[a] for a in anc_effs} if anc_effs else self.anc_effs 
        next_term.id = ApplyAncEffs.gen_id(next_term)
        next_term.comment = f" id({next_term.id})"
        condleft = [next_term]
        processed_conds = dict()
        parent_trace = {next_term.id: None}
        anc_effs_count = 0
        while condleft:
            if self._simplify_w_pre_check_sub(condleft, processed_conds, action.precondition):
                for anc_eff in anc_effs.values():
                    if self.check_ant_match(anc_eff.antecedent.rml, anc_eff.antecedent.anceff_type, next_term, anc_eff.antecedent.awareness, action.derive_condition if action else "never"):
                        self.current_vars.update(ApplyAncEffs.get_vars(next_term))
                        new_terms = self.apply_anc_eff_all_nestings(anc_eff.consequent, next_term, anc_eff.antecedent.awareness, action.derive_condition if action else "never")
                        if self.max_depth_detected > self.problem.depth:
                            self.reset()
                            continue
                        for new_term in new_terms:
                            if ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(new_term)) not in processed_conds:
                                if (self.agent_ref_cap and len([v for v in ApplyAncEffs.get_vars(new_term) if "agent" in v.type_tags]) <= self.agent_ref_cap) or not self.agent_ref_cap:
                                    anc_effs_count += 1
                                    new_term.id = ApplyAncEffs.gen_id(new_term)
                                    new_term.comment = anc_eff.name + f" id({new_term.id}) / parent({next_term.id})"
                                    condleft.append(new_term)
                                    parent_trace[new_term.id] = (anc_eff.name, next_term.id)
                                else:
                                    print("\nVAR CAP EXCEEDED! Printing trace...")
                                    print(anc_eff.name)
                                    trace_id = next_term.id
                                    while parent_trace[trace_id]:
                                        print(f"{parent_trace[trace_id][0]} triggered by...")
                                        trace_id = parent_trace[trace_id][1]
                    self.reset()
            if time.time() - self.start > self.timeout:
                raise TimeoutError("Preprocessing exceeded 30-minute time limit.")
        return list(processed_conds.values())[1:]

    def apply_anc_effs(self):
        self.start = time.time()
        self.timeout = 30 * 60
        all_rmls = self.generate_all_rmls()
        self.domain._predicates = [ApplyAncEffs.term_to_rml(p) for p in all_rmls]
        anc_effs_count = 0
        for action in self.domain.actions:
            self.current_action_vars = set(action.parameters)
            self.current_vars = set(action.parameters)
            for o in action.effect.operands:
                new_terms = self._apply_anc_effs_to_action(o, action)
                if new_terms:
                    action.effect._operands.extend(new_terms)
                    anc_effs_count += len(new_terms)
                if time.time() - self.start > self.timeout:
                    raise TimeoutError("Preprocessing exceeded 30-minute time limit.")

        for action in self.domain.actions:
            diff_vars = ApplyAncEffs._get_vars(action.derive_condition).difference(set(action.parameters)) if isinstance(action.derive_condition, SeparatedRMLTerm) else []
            if diff_vars:
                action._derive_condition = Forall(action.derive_condition, diff_vars)
            for i in range(len(action.precondition._operands)):
                o = action.precondition._operands[i]
                diff_vars = ApplyAncEffs._get_vars(o).difference(set(action.parameters))
                if diff_vars:
                    action._precondition._operands[i] = Forall(o, diff_vars)
            for i in range(len(action.effect._operands)):
                o = action.effect._operands[i]
                diff_vars = ApplyAncEffs._get_vars(o).difference(set(action.parameters))
                if diff_vars:
                    comment = o.comment if hasattr(o, "comment") else None
                    action.effect._operands[i] = Forall(o, diff_vars)
                    action.effect._operands[i].comment = comment

        # apply closure to everything in the initial state
        self.problem._init = list(self.problem.init)
        closure_anc_effs = ["kd45closure__belief", "kd45closure__desire", "kd45closure__intention", "kd45closure__disdain", "kd45closure__love"]
        init_closure = []
        for init_rml in self.problem.init:
            init_closure.extend(self._apply_anc_effs_to_action(init_rml, anc_effs=closure_anc_effs))
        self.problem._init.extend(init_closure)

        if self.problem.init_type == "complete":
            self.domain.gathered_constants = set(self.domain.constants) | set(self.problem.objects) | set(self.domain.agents.values())
            self.domain.lifted_action_names = {a.name for a in self.domain.actions}
            all_rmls_grounded = self._create_grounded_rmls(all_rmls)
            init_strs = [ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(init_rml)) for init_rml in self.problem.init]
            # create the negated (planning agent belief) version of everything NOT in the initial state
            # add that to the initial state  
            for rml_str, rml in all_rmls_grounded.items():
                neg_rml = SeparatedRMLTerm([NOT_MODL()] + rml.nestings, rml.term)
                if not rml.term.always_known and ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(neg_rml)) not in init_strs and rml_str[0] == "<":
                    self.problem._init.append(rml)

        # now we need to convert everything to lifted RMLs
        self.domain._predicates = [ApplyAncEffs.rml_to_lifted_rml(p) for p in self.domain.predicates]
        for action in self.domain.actions:
            action._derive_condition = ApplyAncEffs.term_to_rml(action.derive_condition, to_lifted=True) if isinstance(action.derive_condition, SeparatedRMLTerm) else action.derive_condition
            for i in range(len(action.precondition._operands)):
                action.precondition._operands[i] = ApplyAncEffs.term_to_rml(action.precondition._operands[i], to_lifted=True)
            for i in range(len(action.effect._operands)):
                comment = action.effect._operands[i].comment if hasattr(action.effect._operands[i], "comment") else None
                action.effect._operands[i] = ApplyAncEffs.term_to_rml(action.effect._operands[i], to_lifted=True)
                action.effect._operands[i].comment = comment
        self.problem._init = frozenset([ApplyAncEffs.term_to_rml(init_rml, to_lifted=True) for init_rml in self.problem.init])
        self.problem._goal = [ApplyAncEffs.term_to_rml(goal_rml, to_lifted=True) for goal_rml in self.problem.goal]
        objects = set(self.problem.objects)
        self.problem._objects = objects.union(self.agents.values())
        return self.domain, self.problem, anc_effs_count

class ApplyAncEffsGrounded(ApplyAncEffs):
    def __init__(self, anc_effs: list[AncEff], domain: Domain, problem: Problem, effs_to_apply: list[str] = None):
        anc_effs = {a.name: a for a in anc_effs}
        self.anc_effs = (
            {a: anc_effs[a] for a in anc_effs if a in effs_to_apply}
            if effs_to_apply
            else anc_effs
        )
        self.domain: Domain = domain
        self.problem: Problem = problem
        self.agents: Sequence[Agent] = domain.agents
        self.rml: SeparatedRMLTerm = None
        self.pred: Predicate = None
        self.nesting_terms: list[list[list[Nesting]]] = None
        self.current_nesting_idx = 0
        self.raw_conds: list[Not | SeparatedRMLTerm | Predicate] = None
        self.var_assignment: dict[Variable, Constant] = {}
        self.max_depth_detected = 0

    def reset(self):
        self.rml = None
        self.pred = None
        self.nesting_terms = None
        self.current_nesting_idx = 0
        self.var_assignment = {}
        self.raw_conds = None
        self.max_depth_detected = 0

    def _get_var_assignment(self, var: Variable):
        return self.var_assignment[var][self.current_nesting_idx] if isinstance(self.var_assignment[var], list) else self.var_assignment[var]

    def _ground_list_comp_agents(self, cond_or_rml):
        rmls = []
        for ag in self.agents.values():
            self.var_assignment[Variable("ag", ["agent"])] = ag
            rmls.append(self._apply_rml(cond_or_rml.term))
        return rmls

    def _ground_list_comp_var_agents(self, cond_or_rml):
        pos_or_neg_conds = self._get_pos_or_neg_conds(cond_or_rml.var)
        rmls = []
        for ag in self.agents.values():
            self.var_assignment[Variable("ag", ["agent"])] = ag
            rmls.extend(self._apply_rml_r(pos_or_neg_conds, cond_or_rml.term))
        return rmls

    def _generate_all_rmls(self):
        preds_only = [p for p in self.domain.predicates if isinstance(p, Predicate)]
        variants = {}
        variants.update({ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(p)): SeparatedRMLTerm(list(), p) for p in preds_only})
        variants.update({ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(NOT_MODL()(p))): SeparatedRMLTerm([NOT_MODL()], p) for p in preds_only if not p.always_known})
        action_names = set(a.name for a in self.domain.actions)
        for p in preds_only:
            if str(p)[1:-1] in action_names:
                for action_modl in {*ActionMODLType, *PossibleActionMODLType}:
                    for negation_status in (True, False):
                        for agent in self.agents.values():
                            variant_nestings = [NOT_MODL()] if negation_status else list()
                            variant_nestings.append(Nesting(action_modl, Agent(agent)))
                            srt = SeparatedRMLTerm(variant_nestings, p)
                            variants[ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(srt))] = srt
        for depth in range(1, self.problem.depth + 1):
            for p in preds_only:
                if not p.always_known:
                    for negation_status in (True, False):
                        for generic_modl_permutation in list(itertools.product({*GenericMODLType, *PossibleGenericMODLType}, repeat=depth)):
                            for agent_permutation in list(itertools.product(self.agents.values(), repeat=depth)):
                                variant_nestings = [NOT_MODL()] if negation_status else list() 
                                variant_nestings.extend([Nesting(generic_modl_permutation[i], Agent(Constant(agent_permutation[i], "agent"))) for i in range(depth)])
                                srt_variant = SeparatedRMLTerm(variant_nestings, p)
                                if p.name not in action_names:
                                    variants[ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(srt_variant))] = srt_variant
                                if depth + 1 <= self.problem.depth and str(p)[1:-1] in action_names and not isinstance(variant_nestings[-1], ActionMODLType) and not isinstance(variant_nestings[-1], PossibleActionMODLType):
                                    for action_modl in {*ActionMODLType, *PossibleActionMODLType}:
                                        for agent in self.agents.values():
                                            am_variant_nestings = [v for v in variant_nestings]
                                            am_variant_nestings.append(Nesting(action_modl, Agent(agent)))
                                            srt_variant = SeparatedRMLTerm(am_variant_nestings, p)
                                            variants[ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(srt_variant))] = srt_variant
        return variants

    def _apply_anc_eff_all_anceff_vars(self, anc_eff: AncEff, next_term, awareness: bool, derive_condition: str | SeparatedRMLTerm):
        extra_vars = {v for v in anc_eff.parameters if v not in anc_eff.antecedent_vars}
        # also check for other vars not in the anceff parameters
        if isinstance(derive_condition, SeparatedRMLTerm) and awareness:
            extra_vars.update([n.agent.term for n in derive_condition.nestings if isinstance(n, Nesting) and "dlr__" in n.agent.term.name])
            extra_vars.update([t for t in derive_condition.term.terms if isinstance(derive_condition.term, Predicate) and "dlr__" in t.name])
        if extra_vars:
            results = []
            val_generator = create_valuations(self.domain.gathered_constants, extra_vars)
            for valuation in val_generator:
                for var, val in zip(extra_vars, valuation):
                    self.var_assignment[var] = val
                results.extend(self._apply_anc_eff_all_nestings(anc_eff.consequent, next_term, awareness, derive_condition))
            return results
        else:
            return self._apply_anc_eff_all_nestings(anc_eff.consequent, next_term, awareness, derive_condition)

    def _apply_anc_effs_to_action(self, next_term, action, anc_effs = None):
        anc_effs = {a: self.anc_effs[a] for a in anc_effs} if anc_effs else self.anc_effs 
        next_term.id = ApplyAncEffs.gen_id(next_term)
        next_term.comment = f" id({next_term.id})"
        condleft = [next_term]
        processed_conds = dict()
        while condleft:
            if self._simplify_w_pre_check_sub(condleft, processed_conds, action.precondition):
                for anc_eff in anc_effs.values():
                    if self.check_ant_match(anc_eff.antecedent.rml, anc_eff.antecedent.anceff_type, next_term, anc_eff.antecedent.awareness, action.derive_condition):
                        new_terms = self.apply_anc_eff_all_anceff_vars(anc_eff, next_term, anc_eff.antecedent.awareness, action.derive_condition)
                        if self.max_depth_detected > self.problem.depth:
                            self.reset()
                            continue
                        for new_term in new_terms:
                            if ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(new_term)) not in processed_conds:
                                new_term.id = ApplyAncEffs.gen_id(new_term)
                                new_term.comment = anc_eff.name + f" id({new_term.id}) / parent({next_term.id})"
                                condleft.append(new_term)
                    self.reset()
            if time.time() - self.start > self.timeout:
                raise TimeoutError("Preprocessing exceeded 30-minute time limit.")
        return list(processed_conds.values())[1:]

    def apply_anc_effs(self):
        self.start = time.time()
        self.timeout = 30 * 60
        all_rmls = self.generate_all_rmls()
        self.domain._predicates = [ApplyAncEffs.term_to_rml(p) for p in all_rmls.values()]
        anc_effs_count = 0
        for action in self.domain.actions:
                for o in action.effect.operands:
                    new_terms = self._apply_anc_effs_to_action(o, action.derive_condition, action.precondition)
                    if new_terms:
                        action.effect._operands.extend(new_terms)
                        anc_effs_count += len(new_terms)
                    if time.time() - self.start > self.timeout:
                        raise TimeoutError("Preprocessing exceeded 30-minute time limit.")

        # apply closure to everything in the initial state
        self.problem._init = list(self.problem.init)
        closure_anc_effs = ["kd45closure__belief", "kd45closure__desire", "kd45closure__intention"]#, "kd45closure__disdain", "kd45closure__love"]
        init_closure = []
        for init_rml in self.problem.init:
            init_closure.extend(self._apply_anc_effs_to_action(init_rml, "never", And(), closure_anc_effs))
        self.problem._init.extend(init_closure)

        if self.problem.init_type == "complete":
            init_strs = [ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(init_rml)) for init_rml in self.problem.init]
            # create the negated (planning agent belief) version of everything NOT in the initial state
            # add that to the initial state  
            for rml_str, rml in all_rmls.items():
                neg_rml = SeparatedRMLTerm([NOT_MODL()] + rml.nestings, rml.term)
                if not rml.term.always_known and ApplyAncEffs.sorted_str(ApplyAncEffs.term_to_rml(neg_rml)) not in init_strs and rml_str not in init_strs and rml_str[0] == "<":
                    if "<ITN, alice>(!fight_alice_alice_island)" in rml_str:
                        print()
                    init_strs.append(rml_str)
                    self.problem._init.append(rml)

        # now we need to convert everything to RMLs
        for action in self.domain.actions:
            action._derive_condition = ApplyAncEffs.term_to_rml(action.derive_condition) if isinstance(action.derive_condition, SeparatedRMLTerm) else action.derive_condition
            for i in range(len(action.precondition._operands)):
                action.precondition._operands[i] = ApplyAncEffs.term_to_rml(action.precondition._operands[i])
            for i in range(len(action.effect._operands)):
                comment = action.effect._operands[i].comment if hasattr(action.effect._operands[i], "comment") else None
                action.effect._operands[i] = ApplyAncEffs.term_to_rml(action.effect._operands[i])
                action.effect._operands[i].comment = comment
        self.problem._init = list(self.problem.init)
        self.problem._goal = list(self.problem.goal)
        for i in range(len(self.problem.init)):
            self.problem._init[i] = ApplyAncEffs.term_to_rml(self.problem.init[i])
        for i in range(len(self.problem.goal)):
            self.problem._goal[i] = ApplyAncEffs.term_to_rml(self.problem.goal[i])
        self.problem._init = frozenset(self.problem.init)
        self.problem._goal = [create_and(self.problem.goal)]
        return self.domain, self.problem, anc_effs_count