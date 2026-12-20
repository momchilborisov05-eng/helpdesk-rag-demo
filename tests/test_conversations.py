from helpdesk.answer import Turn
from helpdesk.conversations import Conversations


def test_turns_are_kept_for_a_while_and_then_forgotten():
    now = [0.0]
    c = Conversations(max_turns=2, ttl=100, clock=lambda: now[0])
    key, turns = c.get(None)
    assert turns == []
    for i in range(3):
        c.add(key, Turn(f"q{i}", "a"))
    assert [t.question for t in c.get(key)[1]] == ["q1", "q2"]
    now[0] = 101
    c.expire()
    assert not c._open and c.get(key)[1] == []


def test_an_id_made_up_by_the_visitor_is_replaced_and_memory_is_bounded():
    c = Conversations(max_open=2)
    assert c.get("my-own-id")[0] != "my-own-id"
    for k in "abc":
        c.add(k, Turn("q", "a"))
    assert c.get("a")[1] == [] and c.get("c")[1]
