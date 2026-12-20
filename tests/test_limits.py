from types import SimpleNamespace

import pytest

from helpdesk.limits import Budget, VisitorLimiter, call_cost, visitor_key, worst_case_cost


def usage(inp, out, model=None, iterations=None, cached=0):
    return SimpleNamespace(input_tokens=inp, output_tokens=out, cache_creation_input_tokens=0,
                           cache_read_input_tokens=cached, model=model, iterations=iterations)


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_cost_of_one_opus_answer():
    assert call_cost("claude-opus-5-5", usage(2500, 300)) == pytest.approx(0.016)


def test_a_fallback_is_priced_per_attempt_and_unknown_models_at_the_dearest_rate():
    both = usage(1000, 100, iterations=[usage(1000, 0, "claude-opus-5-5"), usage(1000, 100, "claude-opus-4-8")])
    assert call_cost("claude-opus-4-8", both) == pytest.approx(0.004 + 0.0075)
    assert call_cost("claude-new", usage(1000, 100)) == pytest.approx(0.015)


def test_the_reservation_is_larger_than_any_real_answer():
    assert worst_case_cost(9000, 3000) > call_cost("claude-opus-5-5", usage(4000, 3000))


def test_the_budget_counts_open_reservations():
    b = Budget(1.0, Clock())
    first = b.reserve(0.6)
    assert first and b.reserve(0.6) is None
    b.settle(first, 0.1)
    assert b.spent_today == pytest.approx(0.1)
    assert b.reserve(0.6)


def test_an_unknown_outcome_keeps_the_whole_reservation_and_settling_twice_is_harmless():
    b = Budget(1.0, Clock())
    t = b.reserve(0.3)
    b.settle(t, None)
    b.settle(t, None)
    assert b.spent_today == pytest.approx(0.3)


def test_the_budget_starts_again_the_next_day():
    clock = Clock(86_400 * 100 + 10)
    b = Budget(0.5, clock)
    b.settle(b.reserve(0.5), 0.5)
    assert b.reserve(0.1) is None
    clock.t += 86_400
    assert b.reserve(0.1)


def test_visitor_limits_per_minute_and_per_day():
    clock = Clock()
    lim = VisitorLimiter(2, 3, clock)
    assert [lim.take("a"), lim.take("a")] == [0, 0]
    assert 0 < lim.take("a") <= 61
    assert lim.take("b") == 0
    clock.t += 61
    assert lim.take("a") == 0
    clock.t += 61
    assert lim.take("a") > 3600
    clock.t += 86_400
    assert lim.take("a") == 0


def test_a_visitor_has_only_so_many_questions_open_at_once():
    lim = VisitorLimiter(10, 10, Clock(), at_once=2)
    assert [lim.enter("a"), lim.enter("a"), lim.enter("a"), lim.enter("b")] == [True, True, False, True]
    lim.leave("a")
    assert lim.enter("a") is True


def test_visitors_are_forgotten_after_a_day():
    clock = Clock()
    lim = VisitorLimiter(10, 10, clock)
    lim.take("a")
    clock.t += 50_000
    lim.take("b")
    clock.t += 50_000
    lim.expire()
    assert list(lim._seen) == ["b"]


def test_an_invented_forwarded_address_does_not_give_a_new_allowance():
    real = visitor_key("10.0.0.1", "203.0.113.9", 1)
    assert visitor_key("10.0.0.1", "1.2.3.4, 203.0.113.9", 1) == real == "203.0.113.9"
    assert visitor_key("10.0.0.1", "8.8.8.8", 0) == "10.0.0.1"
    assert visitor_key("10.0.0.1", "203.0.113.9:5123", 1) == real


def test_ipv6_visitors_are_counted_per_network():
    assert visitor_key("2001:db8:1:2::1", None, 0) == visitor_key("2001:db8:1:2:ffff::9", None, 0)
    assert visitor_key("nonsense", None, 0) == "unknown"
