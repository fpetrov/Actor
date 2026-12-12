"""A small public vocabulary for the starting supply task.

The order of entries in this set does not specify an execution order.
A trace may contain any legal sequence. No target, player, prose or role.
"""
from actor_autonomy import Check, Invoke
from actor_autonomy.library import Vocabulary


def provisions():
    return Vocabulary(
        game="vigil.supply.v1", name="vigil.reserve",
        actions=(Invoke(name="vigil.craft"),
                 Invoke(name="vigil.interact", arguments={"operation": "select", "slot": 1, "item": "Bread"}),
                 Invoke(name="vigil.interact", arguments={"operation": "use", "slot": 1, "item": "Bread"}),
                 Invoke(name="vigil.market", arguments={"item": "Bread", "max_spend": 2})),
        prerequisite=(Check(fact="phase", value="day"), Check(fact="coins", value=3),
                      Check(fact="pocket.1", value=""), Check(fact="works", value=0)),
        goal=(Check(fact="coins", value=3), Check(fact="pocket.1", test="ne", value="")))
