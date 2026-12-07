from pddl.core import Domain, Problem
from pddl.logic.base import And
from pddl.logic.effects import When
from ...parsing.core.anc_eff import *
from ...parsing.utils import cleaned_not, create_and, create_valuations

class ApplyAncEffs:
    def __init__(self, anc_effs: list[AncEff], domain: Domain, problem: Problem, effs_to_apply: list[str] = None, lifted: bool = True, agent_ref_cap: int = 5):
        anc_effs = {a.name: a for a in anc_effs}
        self.anc_effs = (
            {a: anc_effs[a] for a in anc_effs if a in effs_to_apply}
            if effs_to_apply
            else anc_effs
        )
        if not lifted and agent_ref_cap is not None:
            raise ValueError("agent_ref_cap should only be set for lifted application.")
        self.agent_ref_cap = agent_ref_cap
        self.current_lifted_vars = set() if lifted else None
        self.lifted = lifted
        self.domain = domain
        self.problem = problem
        self.agents = domain.agents
        self.rml: SeparatedRMLTerm = None
        self.pred: Predicate = None
        self.nesting_terms: list[list[list[Nesting]]] = None
        self.current_nesting_idx = 0
        self.raw_conds: list[Not | SeparatedRMLTerm | Predicate] = None
        self.var_assignment: dict[Variable, Term] = {}
        self.max_depth_detected = 0

    def reset(self):
        self.rml = None
        self.pred = None
        self.nesting_terms = None
        self.current_nesting_idx = 0
        self.var_assignment = {}
        self.raw_conds = None
        self.max_depth_detected = 0
        if self.lifted:
            self.current_lifted_vars = {Variable(v.name, v.type_tags) for v in self.current_action_vars}

    @staticmethod
    def gen_id(term):
        """Generate a unique ID for a condition based on its string representation."""
        # make it a unique 5-character hash
        import hashlib
        m = hashlib.md5()
        m.update(str(hash(term)).encode("utf-8"))
        return m.hexdigest()[:8]

    def check_ant_rml_nestings(self, ant_rml: SeparatedRMLTerm, cond: SeparatedRMLTerm, soft_check: bool):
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

    def check_ant_match(self, ant_rml: SeparatedRMLTerm, ant_rml_type: str, next_term: Not | When | SeparatedRMLTerm, awareness: bool = False, derive_condition: str | SeparatedRMLTerm = "never"):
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
                    if self.check_ant_rml_nestings(ant_rml, next_term, soft_check=True):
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
                    if not self.check_ant_rml_nestings(ant_rml, next_term, soft_check=True):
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
                    if not self.check_ant_rml_nestings(ant_rml, next_term, soft_check=False):
                        return False
                else:
                    if next_term.nestings:
                        return False
                self.pred = next_term.term
                return True
            elif isinstance(ant_rml.term, Predicate):
                if ant_rml.nestings:
                    if not self.check_ant_rml_nestings(ant_rml, next_term, soft_check=False):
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

    def get_positive_conds(self):
        return [c for c in self.raw_conds if not isinstance(c, Not)]

    def get_negative_conds(self):
        return [cleaned_not(c) for c in self.raw_conds if isinstance(c, Not)]

    def get_pos_or_neg_conds(self, var: Variable):
        if var == Variable("pos"):
            return self.get_positive_conds()
        elif var == Variable("neg"):
            return self.get_negative_conds()
        else:
            raise ValueError(f"Unknown variable {var}.")

    def get_var_assignment(self, var: Variable):
        if not self.lifted:
            return self.var_assignment[var][self.current_nesting_idx] if isinstance(self.var_assignment[var], list) else self.var_assignment[var]
        else:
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

    def ground_srt(self, new_rml: SeparatedRMLTerm):
        nestings = []
        for n in new_rml.nestings:
            if isinstance(n, Nesting):
                nestings.append(Nesting(n.mod_type, Agent(self.get_var_assignment(n.agent.term))) if isinstance(n.agent.term, Variable) else n)
            elif isinstance(n, MODLTermWNesting):
                nestings.append(n.__class__(Nesting(n.modl.mod_type, Agent(self.get_var_assignment(n.modl.agent.term)))) if isinstance(n.modl.agent.term, Variable) else n)
            elif isinstance(n, NOT_MODL):
                nestings.append(n)
            else:
                raise ValueError(f"Unknown nesting type {type(n)}.")
        if isinstance(new_rml.term, Predicate):
            terms = list(new_rml.term.terms)
            for i in range(len(terms)):
                if isinstance(terms[i], Variable):
                    terms[i] = self.get_var_assignment(terms[i])
            term = Predicate(new_rml.term.name, *tuple(terms), always_known=new_rml.term.always_known, negated=new_rml.term.negated)
        else:
            term = new_rml.term
        return SeparatedRMLTerm(nestings, term)

    @staticmethod
    def rml_to_lifted_rml(rml: Predicate | RML | Not):
        if isinstance(rml, Predicate):
            return rml
        elif isinstance(rml, Not):
            return cleaned_not(ApplyAncEffs.rml_to_lifted_rml(rml.argument))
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
    def terms_to_rml(terms: list[Nesting | NOT_MODL | Predicate]):
        for i in range(len(terms) - 2, - 1, - 1):
            terms[i] = cleaned_not(terms[i + 1]) if terms[i] == Not else terms[i](terms[i + 1])
        return terms[0]

    @staticmethod
    def extend_srt_terms(srt: SeparatedRMLTerm | Not, existing_nestings: list[Nesting | NOT_MODL] = None):
        rml_terms = list() if not existing_nestings else existing_nestings
        if isinstance(srt, Not):
            srt = srt.argument
            rml_terms.append(Not)
        rml_terms.extend(srt.nestings)
        return (rml_terms, srt.term)

    @staticmethod
    def srt_to_rml(srt: SeparatedRMLTerm | Not, existing_nestings: list[Nesting | NOT_MODL] = None):
        rml_terms, term = ApplyAncEffs.extend_srt_terms(srt, existing_nestings)
        rml_terms.append(term)
        return ApplyAncEffs.terms_to_rml(rml_terms)

    @staticmethod
    def term_to_rml(term: And | When | SeparatedRMLTerm | Not | Predicate, existing_nestings: list[Nesting | NOT_MODL] = None, to_lifted=False):
        if isinstance(term, Predicate):
            return term
        elif isinstance(term, Not):
            return cleaned_not(ApplyAncEffs.term_to_rml(term.argument, existing_nestings, to_lifted))
        elif isinstance(term, SeparatedRMLTerm):
            rml = ApplyAncEffs.srt_to_rml(term, existing_nestings)
            return ApplyAncEffs.rml_to_lifted_rml(rml) if to_lifted else rml
        elif isinstance(term, And):
            return create_and([ApplyAncEffs.term_to_rml(o, existing_nestings, to_lifted) for o in term.operands])
        elif isinstance(term, When):
            return When(ApplyAncEffs.term_to_rml(term.condition, existing_nestings, to_lifted), ApplyAncEffs.term_to_rml(term.effect, existing_nestings, to_lifted))
        elif isinstance(term, Forall):
            return Forall(ApplyAncEffs.term_to_rml(term.effect, existing_nestings, to_lifted), term.variables)
        else:
            raise ValueError(f"Invalid term type: {type(term)}")

    def apply_rml(self, new_rml: SeparatedRMLTerm):
        new_rml = self.ground_srt(new_rml)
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
        rml_terms, term = ApplyAncEffs.extend_srt_terms(srt, rml_terms)
        return SeparatedRMLTerm(rml_terms, term)