"""A configuration written for an earlier release keeps working."""

from pathlib import Path

from deckha.bridge.config import HOME, BridgeConfig

EARLIER = Path(__file__).parent / "keys-0.1.0.yaml"  # the example shipped with 0.1.0


def test_the_example_of_0_1_0_loads_unchanged():
    config = BridgeConfig.load(EARLIER, announce=False)
    assert (len(config.keys), len(config.dials), len(config.buttons)) == (11, 3, 1)
    for page in (HOME, *config.pages):
        assert all(not binding.knobs for binding in config.keys_on(page).values())
