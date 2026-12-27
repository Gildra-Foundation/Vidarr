"""Pin the native build for independent item probes and finalist confirmation."""

from enum import Enum
from .market_effects import digest

BUILD = "94751ab5d42ee428ff4f30b34d45e4c7b0a06dad50d7934bb02ca7710fdab7a0"


class Native(Enum):
    ARCHIVE = ("m51/simc", BUILD)
    DROPS = (
        "m69/scoped",
        "acde947464cb307004c8e58128a89e513e02bdbc7c16bb2eef3756854e758771",
    )
    ENCHANTS = (
        "m70/simc",
        "8296b7d978824772d3c218d36038adc358403fb8df8103028395d29e1b815e8e",
    )

    def executable(self, root):
        return root / self.value[0] / "engine/simc"

    def verify(self, binary):
        if digest(binary) != self.value[1]:
            raise ValueError("wrong binary")
        return self.value[1]
