import json
from mtgengine.xmbridge import XMageBridge
from mtgengine.xmtutor import advise


def _state(step="PRECOMBAT_MAIN", stack=None, layers=None):
    return {"viewer": "me", "active": "me", "step": step, "turn": 3,
            "players": [{"id": "me", "name": "You"}], "stack": stack or [], "layers": layers or []}


def test_tutor_explains_stack_order_and_layers():
    st = _state("DECLARE_BLOCKERS", [{"name": "Lightning Bolt", "targets": ["AI1"]}, {"name": "Giant Growth", "targets": []}],
                [{"layer": "PTChangingEffects_7", "src": "Glorious Anthem", "text": ""},
                 {"layer": "TypeChangingEffects_4", "src": "Blood Moon", "text": ""}])
    tips = {t["title"]: t["text"] for t in advise(st, None)}
    assert any("stack resolves" in k for k in tips)
    layer = next(v for k, v in tips.items() if "Layers" in k)
    assert layer.index("layer 4") < layer.index("layer 7")


def test_tutor_suggests_land_drop():
    ask = {"kind": "priority", "options": [{"label": "Plains - Play Plains"}]}
    assert any("land" in t["text"] for t in advise(_state(), ask))


def test_bridge_poll_and_answer_gate():
    b = XMageBridge(None, [])
    b.ask = {"t": "ask", "id": 5}
    assert not b.answer(4, [0])           # wrong id is refused
    assert b.poll(0)["ask"]["id"] == 5
