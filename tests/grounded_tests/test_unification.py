from pddl.logic.base import And
from pddl.logic.effects import When
from pddl.logic.terms import Variable
from pddl.parser import GRAMMAR_FILE
from refactored_rpmap.parsing.core.anc_eff import *
from refactored_rpmap.preprocessing.apply_anc_effs import ApplyAncEffsGrounded
from refactored_rpmap.parsing.parser_setup import read_pdkbddl_file
from refactored_rpmap.utils import cleaned_not, create_and
from evaluate import parse, ground
import pytest
import os


class TestUnification:
    @pytest.fixture(scope="class", autouse=True)
    def setup(self, request):
        # retrieve the current grammar file
        with open(GRAMMAR_FILE, "r") as f:
            grammar = f.read()
        # we instantiate the ApplyAncEffs class with empty templates for the ancillary effects, domain, and problem
        parse_result = parse(grammar, "\n".join(read_pdkbddl_file(os.path.join(*(os.getcwd().split() + ["tests", "parsing_templates", "problem_template.pdkbddl"])))))
        anc_effs, domain, problem = [anc_eff for anc_eff_set in parse_result[1] for anc_eff in anc_eff_set], parse_result[0], parse_result[2]
        anc_effs, grounded_domain, grounded_problem = ground(anc_effs, domain, problem)
        request.cls.apply_anc_effs = ApplyAncEffsGrounded(anc_effs, grounded_domain, grounded_problem)
        # set up some template data
        request.cls.bel = Nesting(GenericMODLType().BEL, Agent(Variable("a", ["agent"])))
        request.cls.pbel = Nesting(PossibleGenericMODLType().PBEL, Agent(Variable("a", ["agent"])))
        request.cls.des = Nesting(GenericMODLType().DES, Agent(Variable("b", ["agent"])))
        request.cls.pdes = Nesting(PossibleGenericMODLType().PDES, Agent(Variable("b", ["agent"])))
        request.cls.pred = Predicate("secret")
        request.cls.srt = SeparatedRMLTerm(list(), request.cls.pred)
        request.cls.pred_term = SeparatedRMLTerm(list(), PredTerm())
        request.cls.pred_term_modality = SeparatedRMLTerm([self.bel], PredTerm())
        request.cls.pred_term_negated = SeparatedRMLTerm(list(), PredTermNegated())
        request.cls.rml_term = SeparatedRMLTerm(list(), RMLTerm())
        request.cls.rml_term_modality = SeparatedRMLTerm([self.bel], RMLTerm())
        request.cls.rml_term_negated = SeparatedRMLTerm(list(), RMLTermNegated())
        request.cls.leading_nesting = SeparatedRMLTerm([LeadingNesting(self.bel)], RMLTerm())
        request.cls.trailing_nesting = SeparatedRMLTerm([TrailingNesting(self.bel)], RMLTerm())
        request.cls.leading_trailing_nesting = SeparatedRMLTerm([LeadingTrailingNesting(self.bel)], RMLTerm())

    @pytest.fixture(autouse=True)
    def reset_data(self):
        yield
        self.apply_anc_effs._reset()

    # ----- antecedent: {pred} -----
    def test_add_pred(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "add", self.srt)
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_pred_extra_modality(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term, "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_del_pred(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "del", cleaned_not(self.srt))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_extra_modality(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term, "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred is None

    # ----- antecedent: [modality]{pred} -----

    def test_add_pred_w_modalities(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.pred_term_modality, "add", srt)
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_pred_w_modalities_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([NOT_MODL(), self.bel, self.des], PredTerm()), "add", srt)
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_pred_mismatched_modality(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_modality, "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_add_pred_missing_modality(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel, self.des], PredTerm()), "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_add_pred_missing_modality_2(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_modality, "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_del_pred_w_modalities(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel, self.des], PredTerm()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_w_modalities_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([NOT_MODL(), self.bel, self.des], PredTerm()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_mismatched_modality(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_modality, "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred is None

    def test_del_pred_missing_modality(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel, self.des], PredTerm()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred is None

    def test_del_pred_missing_modality_2(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_modality, "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred is None

    # ----- antecedent: !{pred} -----
    def test_add_pred_term_negated(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.pred_term_negated, "add", srt)
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_pred_term_negated_not_negated(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_negated, "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_add_pred_term_negated_extra_modality(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_negated, "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_add_pred_term_negated_extra_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_negated, "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_add_pred_term_negated_triple_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), NOT_MODL(), NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.pred_term_negated, "add", srt)
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_term_negated(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.pred_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_term_negated_extra_modality(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred is None

    def test_del_pred_term_negated_extra_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.pred_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred is None

    def test_del_pred_term_negated_triple_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), NOT_MODL(), NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.pred_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred == self.srt.term

    # ----- antecedent: [modality]!{pred} -----

    def test_add_pred_term_negated_w_modality(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], PredTermNegated()), "add", srt)
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_pred_term_negated_w_modality_2(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.pbel], PredTermNegated()), "add", srt)
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_pred_term_negated_w_modality_3(self):
        srt = SeparatedRMLTerm([self.des, NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.des, self.pbel], PredTermNegated()), "add", srt)
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_pred_term_negated_mismatched_modality(self):
        srt = SeparatedRMLTerm([self.des, NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], PredTermNegated()), "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_add_pred_term_negated_missing_modality(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], PredTermNegated()), "add", srt)
        assert self.apply_anc_effs.pred is None

    def test_del_pred_term_negated_w_modality(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], PredTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_term_negated_w_modality_2(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.pbel], PredTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_term_negated_w_modality_3(self):
        srt = SeparatedRMLTerm([self.des, NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.des, self.pbel], PredTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred == self.srt.term    

    def test_del_pred_term_negated_mismatched_modality(self):
        srt = SeparatedRMLTerm([self.des, NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], PredTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred is None

    def test_del_pred_term_negated_missing_modality(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], PredTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.pred is None

    # ----- antecedent: {rml} ----- 

    def test_add_rml(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", self.srt)
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_modality(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", srt)
        assert self.apply_anc_effs.rml == srt

    def test_add_rml_nested_modality(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", srt)
        assert self.apply_anc_effs.rml == srt

    def test_add_rml_modality_negated(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", srt)
        assert self.apply_anc_effs.rml == srt

    def test_add_rml_not_added(self):
        assert not self.apply_anc_effs._check_ant_match(self.rml_term, "add", cleaned_not(self.srt))
        assert self.apply_anc_effs.rml is None

    def test_del_rml(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "del", cleaned_not(self.srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_rml_modality(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == srt

    def test_del_rml_nested_modality(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == srt

    def test_del_rml_modality_negated(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == srt

    def test_del_rml_not_deleted(self):
        assert not self.apply_anc_effs._check_ant_match(self.rml_term, "del", self.srt)
        assert self.apply_anc_effs.rml is None

    def test_del_rml_not_deleted_2(self):
        assert not self.apply_anc_effs._check_ant_match(self.rml_term, "del", cleaned_not(cleaned_not(self.srt)))
        assert self.apply_anc_effs.rml is None

    def test_del_rml_not_deleted_nested_w_notmodl(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term, "del", srt)
        assert self.apply_anc_effs.rml is None

    # ----- antecedent: [modality]{rml} -----

    def test_add_modality_rml(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_modality, "add", srt)
        assert self.apply_anc_effs.rml == self.srt

    def test_add_modality_rml_no_modality(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_modality, "add", srt)
        assert self.apply_anc_effs.rml is None

    def test_add_modality_rml_no_match(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_modality, "add", srt)
        assert self.apply_anc_effs.rml is None

    def test_add_modality_rml_nested_modality(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel, self.des], RMLTerm()), "add", srt)
        assert self.apply_anc_effs.rml == self.srt

    def test_add_modality_rml_not_added(self):
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_modality, "add", cleaned_not(self.srt))
        assert self.apply_anc_effs.rml is None

    def test_add_modality_rml_nested_modality_soft(self):
        srt = SeparatedRMLTerm([self.bel, self.des, self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel, self.des], RMLTerm()), "add", srt)
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([self.bel], self.pred)

    def test_del_modality_rml(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_modality, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_modality_rml_no_modality(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_modality, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml is None

    def test_del_modality_rml_no_match(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_modality, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml is None

    def test_del_modality_rml_nested_modality(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel, self.des], RMLTerm()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_modality_rml_not_deleted(self):
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_modality, "del", self.srt)
        assert self.apply_anc_effs.rml is None

    def test_del_modality_rml_nested_modality_soft(self):
        srt = SeparatedRMLTerm([self.bel, self.des, self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel, self.des], RMLTerm()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([self.bel], self.pred)

    # ----- antecedent: !{rml} -----
    
    def test_add_rml_term_negated(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "add", srt)
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_term_negated_not_negated(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_negated, "add", srt)
        assert self.apply_anc_effs.rml is None

    def test_add_rml_term_negated_extra_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_negated, "add", srt)
        assert self.apply_anc_effs.rml is None

    def test_add_rml_term_negated_predicate(self):
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_negated, "add", self.srt)
        assert self.apply_anc_effs.rml is None

    def test_add_rml_term_negated_triple_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), NOT_MODL(), NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "add", srt)
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_term_negated_w_cond_modality(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "add", srt)
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([self.pbel], self.pred)

    def test_add_rml_term_negated_w_cond_modality_2(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel, NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "add", srt)
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([NOT_MODL(), self.pbel], self.pred)

    def test_add_rml_term_negated_w_cond_modality_3(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL(), self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "add", srt)
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([self.pbel, self.des], self.pred)

    def test_del_rml_term_negated(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_rml_term_negated_not_negated(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml is None

    def test_del_rml_term_negated_extra_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml is None

    def test_del_rml_term_negated_predicate(self):
        assert not self.apply_anc_effs._check_ant_match(self.rml_term_negated, "del", cleaned_not(self.srt))
        assert self.apply_anc_effs.rml is None

    def test_del_rml_term_negated_triple_negation(self):
        srt = SeparatedRMLTerm([NOT_MODL(), NOT_MODL(), NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_rml_term_negated_w_cond_modality(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([self.pbel], self.pred)

    def test_del_rml_term_negated_w_cond_modality_2(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel, NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([NOT_MODL(), self.pbel], self.pred)

    def test_del_rml_term_negated_w_cond_modality_3(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL(), self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.rml_term_negated, "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([self.pbel, self.des], self.pred)

    # ----- antecedent: [modality]!{rml} -----

    def test_add_rml_term_negated_w_modality(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], RMLTermNegated()), "add", srt)
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_term_negated_w_modality_2(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.pbel], RMLTermNegated()), "add", srt)
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_term_negated_w_modality_3(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.pbel], RMLTermNegated()), "add", srt)
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([self.des], self.srt.term)

    def test_add_rml_term_negated_w_modality_4(self):
        srt = SeparatedRMLTerm([self.des, NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.des, self.pbel], RMLTermNegated()), "add", srt)
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_term_negated_mismatched_modality(self):
        srt = SeparatedRMLTerm([self.des, NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], RMLTermNegated()), "add", srt)
        assert self.apply_anc_effs.rml is None

    def test_add_rml_term_negated_missing_modality(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], RMLTermNegated()), "add", srt)
        assert self.apply_anc_effs.rml is None

    def test_del_rml_term_negated_w_modality(self):
        srt = SeparatedRMLTerm([self.bel, NOT_MODL()], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], RMLTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_rml_term_negated_w_modality_2(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.pbel], RMLTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_rml_term_negated_w_modality_3(self):
        srt = SeparatedRMLTerm([NOT_MODL(), self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.pbel], RMLTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == SeparatedRMLTerm([self.des], self.srt.term)

    def test_del_rml_term_negated_w_modality_4(self):
        srt = SeparatedRMLTerm([self.des, NOT_MODL(), self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.des, self.pbel], RMLTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_rml_term_negated_mismatched_modality(self):
        srt = SeparatedRMLTerm([self.des, NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], RMLTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml is None

    def test_del_rml_term_negated_missing_modality(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], RMLTermNegated()), "del", cleaned_not(srt))
        assert self.apply_anc_effs.rml is None


    # ----- antecedent: {nesting}[bel, ?a]]{rml} ----- 

    def test_add_leading_nesting(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[], []]]

    def test_add_leading_nesting_extra_nesting(self):
        srt = SeparatedRMLTerm([self.des, self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[self.des], []]]

    def test_add_leading_nesting_no_cond_nesting(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.leading_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms is None

    def test_add_leading_nesting_wrong_pos(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.leading_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms is None

    def test_add_leading_nesting_no_match(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.leading_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms is None

    def test_del_leading_nesting(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[], []]]

    def test_del_leading_nesting_extra_nesting(self):
        srt = SeparatedRMLTerm([self.des, self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], []]]

    def test_del_leading_nesting_wrong_pos(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.leading_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms is None

    def test_del_leading_nesting_no_match(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.leading_nesting, "add", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms is None

    # ----- antecedent: [bel, ?a]{nesting}{rml} ----- 

    def test_add_trailing_nesting(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[], []]]

    def test_add_trailing_nesting_no_cond_nesting(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms is None

    def test_add_trailing_nesting_extra_nesting(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[], [self.des]]]

    def test_add_trailing_nesting_wrong_pos(self):
        srt = SeparatedRMLTerm([self.des, self.bel], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms is None

    def test_add_trailing_nesting_no_match(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms is None

    def test_del_trailing_nesting(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[], []]]

    def test_del_trailing_nesting_extra_nesting(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[], [self.des]]]

    def test_del_trailing_nesting_wrong_pos(self):
        srt = SeparatedRMLTerm([self.des, self.bel], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms is None

    def test_del_trailing_nesting_no_match(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.trailing_nesting, "add", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms is None

    # ----- antecedent: {nesting}[bel, ?a]{nesting} ----- 

    def test_add_leading_trailing_nesting(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[], []]]

    def test_add_leading_trailing_nesting_no_cond_nesting(self):
        srt = SeparatedRMLTerm(list(), self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms is None

    def test_add_leading_trailing_nesting_extra_nesting(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[], [self.des]]]

    def test_add_leading_trailing_nesting_extra_nesting_before(self):
        srt = SeparatedRMLTerm([self.des, self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[self.des], []]]

    def test_add_leading_trailing_nesting_extra_nesting_before_and_after(self):
        srt = SeparatedRMLTerm([self.des, self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_add_leading_trailing_nesting_extra_nesting_after_multiple(self):
        srt = SeparatedRMLTerm([self.des, self.bel, self.des, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_add_leading_trailing_nesting_extra_nesting_before_multiple(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_add_leading_trailing_nesting_extra_nesting_before_after_multiple(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.des, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_add_leading_trailing_nesting_multiple_bel(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_add_leading_trailing_nesting_multiple_bel_2(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.des, self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des, self.bel]], [[self.des, self.bel, self.des], []]]

    def test_add_leading_trailing_nesting_no_match(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", srt)
        assert self.apply_anc_effs.nesting_terms is None

    def test_del_leading_trailing_nesting(self):
        srt = SeparatedRMLTerm([self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[], []]
]
    def test_del_leading_trailing_nesting_extra_nesting(self):
        srt = SeparatedRMLTerm([self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[], [self.des]]]

    def test_del_leading_trailing_nesting_extra_nesting_before(self):
        srt = SeparatedRMLTerm([self.des, self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], []]]

    def test_del_leading_trailing_nesting_extra_nesting_before_and_after(self):
        srt = SeparatedRMLTerm([self.des, self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_del_leading_trailing_nesting_extra_nesting_after_multiple(self):
        srt = SeparatedRMLTerm([self.des, self.bel, self.des, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_del_leading_trailing_nesting_extra_nesting_before_multiple(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_del_leading_trailing_nesting_extra_nesting_before_after_multiple(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.des, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_del_leading_trailing_nesting_multiple_bel(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.bel, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_del_leading_trailing_nesting_multiple_bel_2(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.des, self.bel], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des, self.bel]], [[self.des, self.bel, self.des], []]]

    def test_del_leading_trailing_nesting_no_match(self):
        srt = SeparatedRMLTerm([self.des], self.pred)
        assert not self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "del", cleaned_not(srt))
        assert self.apply_anc_effs.nesting_terms is None

    # ----- derived condition testing -----

    def test_derived_cond_always(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "add", When(And(), self.srt), awareness=True, derive_condition="always")

    def test_derived_cond_always_no_awareness(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "add", When(And(), self.srt), awareness=False, derive_condition="always")

    def test_derived_cond_never(self):
        assert not self.apply_anc_effs._check_ant_match(self.pred_term, "add", When(And(), self.srt), awareness=True, derive_condition="never")

    def test_derived_cond_never_no_awareness(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "add", When(And(), self.srt), awareness=False, derive_condition="never")

    def test_derived_cond_srt_awareness(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", When(And(), SeparatedRMLTerm([self.bel], self.pred)), awareness=True, derive_condition=SeparatedRMLTerm([self.bel], self.pred))

    def test_derived_cond_srt_no_awareness(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", When(And(), SeparatedRMLTerm([self.bel], self.pred)), awareness=False, derive_condition=SeparatedRMLTerm([self.bel], self.pred))

    # ----- When formula testing -----

    def test_add_pred_when(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "add", When(And(), self.srt))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_pred_when_w_and(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "add", When(And(), create_and([self.srt])))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_when(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "del", When(And(), cleaned_not(self.srt)))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_del_pred_when_not_negated(self):
        assert not self.apply_anc_effs._check_ant_match(self.pred_term, "del", When(And(), self.srt))
        assert self.apply_anc_effs.pred is None

    def test_del_pred_when_not_negated_2(self):        
        assert not self.apply_anc_effs._check_ant_match(self.pred_term, "del", When(And(), cleaned_not(cleaned_not(self.srt))))
        assert self.apply_anc_effs.pred is None

    def test_del_pred_when_w_and(self):
        assert self.apply_anc_effs._check_ant_match(self.pred_term, "del", When(And(), create_and([cleaned_not(self.srt)])))
        assert self.apply_anc_effs.pred == self.srt.term

    def test_add_rml_when(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", When(And(), self.srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_when_multiple_cond(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", When(And(self.pred, Predicate("test")), self.srt))
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_when_w_and(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "add", When(And(), create_and([self.srt])))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_rml_when(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "del", When(And(), cleaned_not(self.srt)))
        assert self.apply_anc_effs.rml == self.srt

    def test_del_rml_when_not_negated(self):
        assert not self.apply_anc_effs._check_ant_match(self.rml_term, "del", When(And(), self.srt))
        assert self.apply_anc_effs.rml is None

    def test_del_rml_when_w_and(self):
        assert self.apply_anc_effs._check_ant_match(self.rml_term, "del", When(And(), create_and([cleaned_not(self.srt)])))
        assert self.apply_anc_effs.rml == self.srt

    def test_add_rml_when_complex(self):
        srt = SeparatedRMLTerm([self.des, self.des, self.bel, self.des, self.des], self.pred)
        assert self.apply_anc_effs._check_ant_match(self.leading_trailing_nesting, "add", When(And(), srt))
        assert self.apply_anc_effs.nesting_terms == [[[self.des], [self.des]]]

    def test_del_rml_when_complex(self):
        srt = SeparatedRMLTerm([NOT_MODL()], self.pred)
        assert not self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([self.bel], RMLTermNegated()), "del", When(And(), cleaned_not(srt)))
        assert self.apply_anc_effs.rml is None

    # ----- type error testing ----- 
    def test_unknown_antecedent_rml_term_type(self):
        with pytest.raises(PDDLValidationError):
            self.apply_anc_effs._check_ant_match(SeparatedRMLTerm(list(), Variable("v")), "add", self.srt)
        
    def test_unknown_antecedent_rml_type_2(self):
        with pytest.raises(PDDLValidationError):
            self.apply_anc_effs._check_ant_match(self.srt, "del", cleaned_not(When(And(), self.srt)))

    def test_unknown_nesting_term_type(self):
        with pytest.raises(PDDLValidationError):
            self.apply_anc_effs._check_ant_match(SeparatedRMLTerm([MODLTermWNesting(self.bel)], RMLTerm()), "add", SeparatedRMLTerm([self.bel], self.pred))
