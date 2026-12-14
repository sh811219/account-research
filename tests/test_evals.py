from account_research import evals
from account_research.models import Confidence, Signal, Source, UseCase


def sig(uc, strength=Confidence.high, claim="Hiring to migrate AngularJS to React", url="https://jobs.example.com/1"):
    return Signal(claim=claim, why_it_matters="x", use_case=uc, strength=strength,
                  sources=[Source(url=url)])


def test_cases_load():
    cases = evals.load_cases()
    assert {c.id for c in cases} >= {"nubank", "itau", "wayfair"}


def test_score_recall_extra_and_weak_ignored():
    case = evals.EvalCase("x", "x.com", {UseCase.migration, UseCase.testing})
    r = evals.score(case, [sig(UseCase.migration), sig(UseCase.security),
                           sig(UseCase.testing, strength=Confidence.low)])
    assert r.recall == 0.5 and r.extra == {UseCase.security} and r.passed


def test_leaks_fail_the_case():
    case = evals.EvalCase("x", "x.com", {UseCase.migration})
    r = evals.score(case, [sig(UseCase.migration, url="https://devin.ai/customers/x")])
    assert r.leaked and r.recall == 0 and not r.passed
    r = evals.score(case, [sig(UseCase.migration, claim="They use Devin for migrations")])
    assert r.leaked
